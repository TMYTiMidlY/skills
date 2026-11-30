import contextlib
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from unittest.mock import patch

from test_orca_dispatch import FakeOrcaCase, dispatch
import orca_watch


class OrcaWatchTests(FakeOrcaCase):
    def setUp(self):
        super().setUp()
        self.config = self.root / "config.json"
        self.config.write_text('{"state_file":"cursor.json","repos":["owner/repo"]}')
        self.outbox = self.root / "outbox.json"
        self.recipient = "orca_session_id:foreground"

    def invoke_watch(self):
        with contextlib.redirect_stdout(io.StringIO()) as output, contextlib.redirect_stderr(io.StringIO()) as error:
            code = orca_watch.main(["--config", str(self.config), "--outbox", str(self.outbox),
                                    "--to", self.recipient, "--once"])
        return code, output.getvalue(), error.getvalue()

    def test_no_change_stays_quiet(self):
        with patch.object(orca_watch, "watcher", return_value={"events": []}) as poll:
            self.assertEqual(self.invoke_watch(), (0, "", ""))
            poll.assert_called_once_with(self.config, "--once")
        self.assertFalse(self.calls("orchestration send"))
        self.assertFalse(self.outbox.is_file())

    def test_ack_only_after_durable_receipt_and_restart_deduplicates(self):
        acknowledgments = []

        def watch(_config, *flags):
            if flags[0] == "--ack":
                batch = dispatch.read_ledger(self.outbox)["batches"][flags[1]]
                self.assertTrue(batch["messageId"])
                acknowledgments.append(flags[1])
                if len(acknowledgments) == 1:
                    raise dispatch.DispatchError("simulated crash after delivery")
                return None
            return {"batch_id": "batch-a", "events": []}

        with patch.object(orca_watch, "watcher", side_effect=watch):
            self.assertEqual(self.invoke_watch()[0], 1)
            with patch.dict(os.environ, ORCA_TERMINAL_HANDLE="term_restarted"):
                code, output, error = self.invoke_watch()
                self.assertEqual(code, 0, error)
                self.assertEqual(json.loads(output)["batch_id"], "batch-a")
                self.assertEqual(self.invoke_watch(), (0, "", ""))
        calls = self.calls("orchestration send")
        self.assertEqual(len(calls), 1)
        self.assertEqual(json.loads(calls[0]["body"]), {"batch_id": "batch-a"})
        self.assertEqual(acknowledgments, ["batch-a", "batch-a", "batch-a"])

    def test_send_timeout_replays_and_acks_one_batch(self):
        self.state(loseReceipt="orchestration send")
        with patch.object(orca_watch, "watcher", side_effect=[{"batch_id": "batch-b", "events": []}, None]) as poll:
            self.assertEqual(self.invoke_watch()[0], 0)
            self.assertEqual(poll.call_args.args[1:], ("--ack", "batch-b"))
        calls = self.calls("orchestration send")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1])

    def test_unknown_delivery_is_preserved_and_never_acked(self):
        real = dispatch.Orca.mutation
        with patch.object(dispatch.Orca, "mutation", side_effect=dispatch.OrcaError("runtime_timeout")), \
             patch.object(orca_watch, "watcher", return_value={"batch_id": "batch-c", "events": []}) as poll:
            self.assertEqual(self.invoke_watch()[0], 1)
            poll.assert_called_once_with(self.config, "--once")
        with patch.object(dispatch.Orca, "mutation", real), \
             patch.object(orca_watch, "watcher", return_value={"batch_id": "batch-c", "events": []}) as poll:
            code, _, error = self.invoke_watch()
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(error)["error"]["code"], "reconciliation_required")
            poll.assert_called_once_with(self.config, "--once")
        self.assertFalse(self.calls("orchestration send"))

    def test_sigterm_reaps_blocking_watcher_child(self):
        marker = self.root / "child.pid"
        (self.root / "github_watch.py").write_text(
            f"from pathlib import Path\nimport os, time\nPath({str(marker)!r}).write_text(str(os.getpid()))\n"
            "time.sleep(90)\n")
        code = (f"import sys; sys.path.insert(0, {str(dispatch.SCRIPTS)!r}); import orca_watch; "
                f"from pathlib import Path; orca_watch.SCRIPTS=Path({str(self.root)!r}); "
                f"raise SystemExit(orca_watch.main({['--config', str(self.config), '--outbox', str(self.outbox), '--to', self.recipient]!r}))")
        with subprocess.Popen([sys.executable, "-B", "-c", code], cwd=self.cwd,
                              stderr=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
            try:
                deadline = time.monotonic() + 6
                while not marker.is_file() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertTrue(marker.is_file())
                child = int(marker.read_text())
                process.send_signal(signal.SIGTERM)
                stdout, stderr = process.communicate(timeout=6)
                self.assertEqual((process.returncode, stdout, stderr), (0, "", ""))
                self.assertFalse(Path(f"/proc/{child}").exists())
            finally:
                if process.poll() is None:
                    process.terminate()
