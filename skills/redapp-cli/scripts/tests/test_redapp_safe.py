from base64 import b64decode
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import redapp_safe as safe


PNG = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aF8sAAAAASUVORK5CYII=")
RUNTIME = Path(f"/run/user/{os.getuid()}")


class RedappSafeTests(unittest.TestCase):
    def setUp(self):
        temp_parent = RUNTIME if RUNTIME.is_dir() else Path.cwd() / ".agent-tasks"
        self.root = Path(tempfile.mkdtemp(prefix="redapp-safe-test-", dir=temp_parent))
        self.home = self.root / "credential-fixture"
        self.home.mkdir(mode=0o700)
        self.credential = self.home / "credentials.json"
        self.jobs = []
        self.fixture = self.root / "fake-npm-package"
        shutil.copytree(Path(__file__).with_name("fixtures"), self.fixture)
        self.cli = self.fixture / "redapp" / "index.mjs"
        self.cli.chmod(0o700)

    def tearDown(self):
        for task in self.jobs:
            safe.quiet(["systemctl", "--user", "stop", safe.service(task)])
            state = RUNTIME / "redapp-safe" / task
            if state.is_dir():
                self.assertEqual(safe.quiet(["trash-put", "--", str(state)]), 0)
        self.home.chmod(0o700)
        self.assertEqual(safe.quiet(["trash-put", "--", str(self.root)]), 0)

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-B", str(safe.SCRIPT), *args],
            env={**os.environ, "SKILLHUB_UPLOAD_HOME": str(self.home)},
            text=True, capture_output=True, timeout=15, check=False,
        )

    def start(self, command="login", *args):
        run = self.run_cli("start", "--cli", str(self.cli), command, *args)
        lines = run.stdout.splitlines()
        if lines:
            self.jobs.append(json.loads(lines[0])["taskId"])
        return run

    def wait_state(self, task, wanted):
        for _ in range(100):
            run = self.run_cli("status", task)
            state = json.loads(run.stdout.splitlines()[0])
            if state["state"] in wanted:
                return run, state
            time.sleep(0.05)
        self.fail(f"Unexpected terminal state: {state['state']}")

    def need_systemd(self):
        if (not RUNTIME.is_dir() or not shutil.which("node")
                or safe.quiet(["systemctl", "--user", "show-environment"])):
            self.skipTest("Linux user systemd and Node.js are required for the integration fixture")

    def test_single_file_mount_rejected_before_backend_launch(self):
        self.credential.touch()
        with patch.dict(os.environ, {"SKILLHUB_UPLOAD_HOME": str(self.home)}), \
             patch.object(sys, "argv", [str(safe.SCRIPT), "start", "--cli", str(self.cli), "login"]), \
             patch.object(safe, "mountpoints", return_value=[str(self.credential)]), \
             patch.object(safe, "quiet") as external:
            with self.assertRaisesRegex(safe.SafeError, "单文件挂载点"):
                safe.main()
        external.assert_not_called()
        self.assertFalse((self.root / "events").exists())

    def test_unwritable_directory_rejected_before_refresh(self):
        if os.geteuid() == 0:
            self.skipTest("a non-root user is required to exercise filesystem write permissions")
        self.credential.touch()
        self.home.chmod(0o500)
        run = self.start("login", "--refresh-fixture")
        self.assertEqual(run.returncode, 1)
        self.assertIn("原子写回预检失败", run.stderr)
        self.assertEqual(run.stdout, "")
        self.assertFalse((self.root / "events").exists())

    def test_required_prompt_fields_and_exact_values(self):
        png = self.home / "auth-qr.png"
        png.write_bytes(PNG)
        original = {
            "type": "auth_device_code", "userCode": "FAKE-ONLY",
            "authorizeH5Url": "https://fixture.invalid/authorize",
            "authorizeCommonUrl": "xhsdiscover://fixture", "qrCodePath": str(png),
            "expiresAt": (datetime.now(timezone(timedelta(hours=8))) + timedelta(minutes=1)).isoformat(),
        }
        parsed = safe.protocol_payload("PROMPT:" + json.dumps(original), "PROMPT:")
        fields, _ = safe.checked_prompt(parsed, self.home)
        self.assertEqual(fields, {key: original[key] for key in ("type", *safe.FIELDS)})
        for key in safe.FIELDS:
            with self.subTest(key=key), self.assertRaisesRegex(safe.SafeError, key):
                safe.checked_prompt({k: v for k, v in parsed.items() if k != key}, self.home)
        with self.assertRaisesRegex(safe.SafeError, "authorizeH5Url"):
            safe.checked_prompt({**parsed, "authorizeH5Url": parsed["authorizeCommonUrl"]}, self.home)
        legacy = {key: value for key, value in parsed.items() if key != "expiresAt"}
        legacy["expiresAtMs"] = 4102444800123
        self.assertEqual(safe.checked_prompt(legacy, self.home)[0]["expiresAt"], "2100-01-01T00:00:00.123+00:00")

    def test_original_user_service_finishes_after_start_exits(self):
        self.need_systemd()
        started = self.start()
        self.assertEqual(started.returncode, 0, started.stderr)
        task = self.jobs[-1]
        _, state = self.wait_state(task, {"awaiting_authorization", "failed", "interrupted"})
        self.assertEqual(state["state"], "awaiting_authorization", state)
        self.assertTrue(state["serviceActive"])
        self.assertFalse(self.credential.exists())
        self.assertNotIn("FAKE-ONLY", started.stdout)
        private = self.run_cli("status", task, "--show-prompt")
        self.assertEqual(private.returncode, 0, private.stderr)
        prompt = safe.protocol_payload(private.stdout.splitlines()[0], "PROMPT:")
        self.assertEqual(prompt["userCode"], "FAKE-ONLY")
        self.assertEqual(prompt["authorizeH5Url"], "https://fixture.invalid/authorize")
        self.assertTrue(safe.valid_png(Path(prompt["qrCodePath"])))
        self.assertEqual(prompt["expiresAt"], state["expiresAt"])
        self.assertNotIn("FAKE-ONLY", (RUNTIME / "redapp-safe" / task / "state.json").read_text())

        duplicate = self.start("login", "--refresh-fixture")
        self.assertEqual(duplicate.returncode, 1)
        self.assertFalse((self.root / "events").exists())
        (self.root / "approve").touch()
        done, state = self.wait_state(task, {"completed", "failed", "interrupted"})
        self.assertEqual(state["state"], "completed", state)
        self.assertTrue(state["credentialsWritten"])
        self.assertTrue(self.credential.is_file())
        self.assertEqual((self.root / "events").read_text().splitlines(), ["/oauth/exchange"])
        self.assertIn("RESULT_JSON:", done.stdout)
        self.assertNotIn("synthetic-only", done.stdout)
        self.assertNotIn("PROMPT:", self.run_cli("status", task, "--show-prompt").stdout)

    def test_writable_directory_allows_one_silent_refresh(self):
        self.need_systemd()
        self.assertEqual(self.start("login", "--refresh-fixture").returncode, 0)
        _, state = self.wait_state(self.jobs[-1], {"failed", "completed", "interrupted"})
        self.assertEqual(state["state"], "completed", state)
        self.assertTrue(state["credentialsWritten"])
        self.assertEqual((self.root / "events").read_text().splitlines(), ["/oauth/refresh"])

    def test_write_preflight_repeats_before_exchange(self):
        self.need_systemd()
        if os.geteuid() == 0:
            self.skipTest("a non-root user is required to exercise filesystem write permissions")
        self.assertEqual(self.start().returncode, 0)
        task = self.jobs[-1]
        _, state = self.wait_state(task, {"awaiting_authorization", "failed", "interrupted"})
        self.assertEqual(state["state"], "awaiting_authorization", state)
        self.home.chmod(0o500)
        (self.root / "approve").touch()
        result, state = self.wait_state(task, {"failed", "completed", "interrupted"})
        self.assertEqual(state["state"], "failed", state)
        self.assertIn("CREDENTIAL_WRITE_UNSAFE", result.stdout)
        self.assertFalse((self.root / "events").exists())
        self.assertFalse(self.credential.exists())

    def test_preview_result_keeps_link_and_png_while_omitting_secrets(self):
        self.need_systemd()
        qr = self.root / "preview.png"
        started = self.start("preview", "--confirm", "fixture", "--qr-out", str(qr))
        self.assertEqual(started.returncode, 0, started.stderr)
        result, state = self.wait_state(self.jobs[-1], {"failed", "completed", "interrupted", "incomplete"})
        self.assertEqual(state["state"], "completed", state)
        payload = safe.protocol_payload(result.stdout.splitlines()[1], "RESULT_JSON:")
        self.assertEqual(payload["data"], {"previewUrl": "xhsdiscover://fixture_develop", "qrCodePath": str(qr)})
        self.assertTrue(safe.valid_png(qr))
