import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import orca_dispatch as dispatch


THREAD = "01234567-4321-7654-8abc-123456789012"
ACCOUNT = "f2345678-9abc-4def-8abc-123456789012"


def fake_orca(args):
    """Subprocess fixture implementing the installed CLI's JSON envelopes."""
    path = Path(os.environ["FAKE_ORCA_STATE"])
    state = json.loads(path.read_text())
    body = sys.stdin.read() if "--spec-file" in args or "--body-file" in args else None
    state.setdefault("calls", []).append({"argv": args, "body": body})

    def flag(key):
        return args[args.index(key) + 1] if key in args else None

    def emit(result=None, *, error=None, exit_code=None):
        path.write_text(json.dumps(state))
        reply = {"ok": error is None, "_meta": {"runtimeId": state.get("runtimeId", "fake-runtime")}}
        reply.update({"error": {"code": error}} if error else {"result": result})
        print(json.dumps(reply))
        return (1 if error else 0) if exit_code is None else exit_code

    operation = " ".join(args[:2]) if args[0] != "status" else "status"
    request = flag("--retry-request")
    receipts = state.setdefault("receipts", {})
    if operation == "status":
        return emit({"runtime": {"state": "ready", "reachable": not state.get("unavailable"),
                                 "runtimeId": state.get("runtimeId", "fake-runtime")}})
    if operation == "worktree show":
        return emit({"worktree": {"id": "fake-worktree", "path": str(Path.cwd())}},
                    error="worktree_not_found" if state.get("missingWorkspace") else None)
    if operation == "orchestration request-show":
        request = flag("--request")
        return emit({"requestId": request, "state": "completed" if request in receipts else "absent"})
    if request in receipts:
        return emit(receipts[request])
    if operation == "orchestration run-show":
        return emit({"run": {"id": flag("--id")}})
    terminal = {"handle": "term_fixture", "worktreeId": "fake-worktree", "worktreePath": str(Path.cwd()),
                "executionHostId": "local", "incarnationId": state.get("incarnation", "incarnation-one"),
                "processId": int(os.environ["FAKE_ROOT_PID"]), "writable": True, "connected": True}
    if operation == "terminal create":
        state.update(pane=True, alive=True, statusCard=False)
        if state.get("loseCreate"):
            return emit(error="runtime_timeout")
        return emit({"terminal": terminal})
    if operation == "terminal show":
        if flag("--terminal") != terminal["handle"] or not state.get("pane"):
            return emit(error="terminal_handle_stale")
        return emit({"terminal": terminal})
    if operation == "terminal read":
        tail = ["› Ask Codex to do anything", "? for shortcuts"]
        if state.get("statusCard"):
            tail.extend(["│ Model: gpt-6.2-sol │", f"│ Session: {state.get('thread', THREAD)} │",
                         f"│ Permissions: {state.get('permission', 'Full Access')} │"])
        return emit({"terminal": {"source": "screen", "tail": tail}})
    if operation == "terminal send":
        state["statusCard"] = True
        return emit({"accepted": True})
    if operation == "terminal close":
        state.update(pane=False, alive=False)
        return emit({"close": {"handle": flag("--terminal"), "ptyKilled": True}})
    if operation == "orchestration worker-start":
        result = {"state": "failed" if state.get("startFailed") else "ready",
                  "runId": flag("--run"), "taskId": "task_fixture", "dispatchId": "ctx_fixture",
                  "stage": "agent_readiness" if state.get("startFailed") else "input_accepted",
                  "turnStart": "observed"}
    elif operation == "orchestration worker-show":
        return emit({"dispatchId": flag("--dispatch"), "runId": "run_fixture", "state": "ready",
                     "liveness": "live" if state.get("alive") else "exited", "activity": "working" if
                     state.get("alive") and not state.get("settled") else "idle",
                     "terminal": state.get("workerTerminal", "term_fixture")})
    elif operation == "orchestration worker-read":
        return emit({"source": flag("--source"), "projection": ["fixture output"], "cursor": flag("--cursor")})
    elif operation == "orchestration worker-stop":
        result = {"state": "stop_unknown", "dispatchId": flag("--dispatch"), "processAction": "none",
                  "lastError": "The worker terminal is external; no terminal was closed."}
    elif operation == "orchestration worker-release":
        result = {"state": "retained", "dispatchId": flag("--dispatch"), "processAction": "none",
                  "reason": state.get("retainReason", "external_terminal")}
    elif operation == "orchestration send":
        result = {"message": {"id": f"msg_{len(receipts) + 1}"}}
    elif operation == "orchestration gate-list":
        return emit({"gates": [{"id": "gate_fixture", "status": "pending"}]})
    elif operation == "orchestration gate-resolve":
        result = {"gate": {"id": flag("--id"), "status": "resolved"}}
    else:
        return emit(error="invalid_argument")
    if request:
        receipts[request] = result
    if state.get("loseReceipt") == operation:
        state.pop("loseReceipt")
        return emit(error="runtime_timeout")
    return emit(result, exit_code=(1 if result.get("state") in {"failed", "stop_unknown"} else 0))


class FakeOrcaCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="orca-contract-"))
        self.addCleanup(subprocess.run, [shutil.which("trash-put"), str(self.root)], check=True)
        self.cwd = self.root / "workspace"
        self.cwd.mkdir()
        self.cli = self.root / "orca-cli"
        self.cli.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} -B "
                            f"{shlex.quote(str(Path(__file__).resolve()))} --fake-orca \"$@\"\n")
        self.cli.chmod(0o700)
        self.fake_state = self.root / "fake.json"
        self.fake_state.write_text("{}")
        self.ledger = self.root / "task.json"
        self.prompt = self.root / "prompt"
        self.prompt.write_text("Work on the assigned fixture.")
        self.registry = self.root / "accounts.toml"
        self.home = self.root / "entrypoints" / "codex-accounts" / ACCOUNT / "home"
        self.home.mkdir(parents=True)
        (self.home / "auth.json").write_text("{}")
        (self.home / ".orca-managed-home").write_text(ACCOUNT + "\n")
        self.registry.write_text(f'[ljy]\nkind = "orca-managed"\nhome = "{self.home}"\n'
                                 f'orca_user_data = "{self.home.parents[2]}"\n'
                                 f'orca_account_id = "{ACCOUNT}"\n')
        self.wrapper = self.root / "codex-ljy"
        self.wrapper.write_text("#!/bin/sh\nexit 0\n")
        self.wrapper.chmod(0o700)
        environment = {key: value for key, value in os.environ.items()
                       if not key.startswith(("ORCA_", "SUPERAGENT_"))}
        environment.update(ORCA_CLI_COMMAND=str(self.cli), ORCA_TERMINAL_HANDLE="term_coordinator",
                           FAKE_ORCA_STATE=str(self.fake_state), FAKE_ROOT_PID=str(os.getpid()))
        patcher = patch.dict(os.environ, environment, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.process = patch.object(dispatch, "terminal_process", return_value={
            "pid": os.getpid(), "generation": dispatch.process_stat(os.getpid()), "homeVerified": True})
        self.process_mock = self.process.start()
        self.addCleanup(self.process.stop)
        proof = patch.object(dispatch, "recorded_process_live", side_effect=lambda _terminal: self.state().get("alive", False))
        proof.start()
        self.addCleanup(proof.stop)

    def state(self, **changes):
        data = json.loads(self.fake_state.read_text())
        if changes:
            data.update(changes)
            self.fake_state.write_text(json.dumps(data))
        return data

    def calls(self, operation):
        return [item for item in self.state().get("calls", []) if " ".join(item["argv"][:2]) == operation]

    def invoke(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            code = dispatch.main(["--ledger", str(self.ledger), *args])
        return code, json.loads(output.getvalue())

    def launch(self, action="start", *options):
        return self.invoke(action, "--cwd", str(self.cwd), "--account", "ljy", "--registry", str(self.registry),
                           "--codex-bin", sys.executable, "--wrapper-dir", str(self.root), "--prompt-file",
                           str(self.prompt), "--run", "run_fixture", "--sandbox", "danger-full-access",
                           "--approval-policy", "never", "--model", "gpt-6.2-sol", *options)


class DispatchTests(FakeOrcaCase):
    def test_mode_detection_respects_workspace_and_explicit_overrides(self):
        self.assertEqual(dispatch.detect(self.cwd, 2, workspace=True)[0]["backend"], "orca")
        self.state(missingWorkspace=True)
        self.assertEqual(dispatch.detect(self.cwd, 2, workspace=True)[0]["reason"], "worktree_not_found")
        with patch.dict(os.environ, SUPERAGENT_BACKEND="sdk"):
            self.assertEqual(dispatch.detect(self.cwd, 2)[0]["backend"], "sdk")
        with patch.dict(os.environ, SUPERAGENT_BACKEND="orca", ORCA_CLI_COMMAND="",
                        SUPERAGENT_ORCA_CLI=str(self.cli)):
            self.assertEqual(dispatch.detect(self.cwd, 2)[0]["backend"], "orca")
        with patch.dict(os.environ, ORCA_CLI_COMMAND=""):
            self.assertEqual(dispatch.detect(self.cwd, 2)[0]["reason"], "no_orca_context")

    def test_sdk_fallback_delegates_and_pins_single_controller(self):
        self.state(unavailable=True)
        original_run = subprocess.run

        def sdk(argv, **kwargs):
            if "codex_dispatch.py" not in Path(argv[2]).name:
                return original_run(argv, **kwargs)
            self.assertEqual(argv[argv.index("--codex-home") + 1], str(self.home))
            self.assertEqual(kwargs["input"], self.prompt.read_text())
            Path(argv[argv.index("--receipt-json") + 1]).write_text(json.dumps({
                "status": "completed", "thread_id": THREAD, "final_message": "SDK output"}))
            return subprocess.CompletedProcess(argv, 0)

        with patch.object(dispatch.subprocess, "run", side_effect=sdk):
            code, result = self.launch()
        self.assertEqual(code, 0, result)
        self.assertEqual(result["result"]["backend"], "sdk")
        self.state(unavailable=False)
        self.assertEqual(self.invoke("read")[1]["result"]["text"], "SDK output")
        with patch.dict(os.environ, SUPERAGENT_BACKEND="orca"):
            self.assertEqual(self.invoke("send", "--subject", "same", "--body-file", str(self.prompt))[0], 1)
        self.assertEqual(self.calls("terminal create"), [])

    def test_wrapper_admission_and_exact_delivery(self):
        code, result = self.launch()
        self.assertEqual(code, 0, result)
        terminal = self.calls("terminal create")[0]["argv"]
        command = terminal[terminal.index("--command") + 1]
        self.assertIn(str(self.wrapper), command)
        self.assertIn(f"CODEX_HOME={self.home}", command)
        self.assertIn("--no-daemon --sandbox danger-full-access --ask-for-approval never", command)
        start = self.calls("orchestration worker-start")[0]
        self.assertIn("--terminal", start["argv"])
        self.assertNotIn("--account", start["argv"])
        self.assertNotIn("--model", start["argv"])
        self.assertEqual(start["body"], self.prompt.read_text())
        self.assertEqual(dispatch.read_ledger(self.ledger)["account"]["accountId"], ACCOUNT)
        self.assertEqual(self.invoke("status")[1]["result"]["worker"]["liveness"], "live")
        self.assertEqual(self.invoke("read", "--cursor", "1")[1]["result"]["cursor"], "1")
        code, result = self.invoke("send", "--subject", "follow-up", "--body-file", str(self.prompt))
        self.assertEqual(code, 0, result)
        sent = self.calls("orchestration send")[0]["argv"]
        self.assertEqual(sent[sent.index("--to") + 1], "term_fixture")
        duplicate = self.invoke("send", "--subject", "follow-up", "--body-file", str(self.prompt))
        self.assertTrue(duplicate[1]["result"]["replayed"])
        self.assertEqual(len(self.calls("orchestration send")), 1)
        self.assertEqual(self.launch()[0], 1)
        self.assertEqual(len(self.calls("orchestration worker-start")), 1)

    def test_process_home_mismatch_closes_before_worker_start(self):
        self.process_mock.side_effect = dispatch.DispatchError("unexpected CODEX_HOME", "account_mismatch")
        self.assertEqual(self.launch()[1]["error"]["code"], "account_mismatch")
        self.assertEqual(self.calls("orchestration worker-start"), [])
        self.assertEqual(len(self.calls("terminal close")), 1)

    def test_real_proc_home_probe_with_child(self):
        child_env = {**os.environ, "CODEX_HOME": str(self.home)}
        with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], cwd=self.cwd,
                              env=child_env) as child:
            try:
                expected = {"codex": sys.executable, "home": str(self.home)}
                # Use the unpatched implementation on a real child.
                self.process.stop()
                try:
                    proof = dispatch.terminal_process(child.pid, expected, self.cwd)
                    self.assertEqual(proof["pid"], child.pid)
                    with self.assertRaisesRegex(dispatch.DispatchError, "unexpected CODEX_HOME"):
                        dispatch.terminal_process(child.pid, {**expected, "home": str(self.root)}, self.cwd)
                finally:
                    self.process.start()
            finally:
                child.terminate()

    def test_read_only_resume_is_rejected_until_explicit_policy_takes_effect(self):
        self.state(permission="Read Only (never)")
        args = ("--thread", THREAD, "--resume-checked")
        self.assertEqual(self.launch("resume", *args)[1]["error"]["code"], "policy_mismatch")
        self.assertFalse(self.calls("orchestration worker-start"))
        self.state(permission="Full Access")
        code, result = self.launch("resume", *args)
        self.assertEqual(code, 0, result)
        command = self.calls("terminal create")[-1]["argv"]
        launch = command[command.index("--command") + 1]
        self.assertTrue(launch.endswith(f"resume {THREAD}"))
        self.assertIn("--sandbox danger-full-access", launch)

    def test_inner_start_failure_is_failure_even_with_ok_envelope(self):
        self.state(startFailed=True)
        code, result = self.launch()
        self.assertEqual(code, 1)
        self.assertEqual(result["result"]["phase"], "failed")
        self.assertEqual(dispatch.read_ledger(self.ledger)["dispatchId"], "ctx_fixture")

    def test_active_original_writer_prevents_resume(self):
        locks = self.home / "thread-writer-locks"
        locks.mkdir()
        with (locks / f"{THREAD}.lock").open("w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            code, result = self.launch("resume", "--thread", THREAD, "--resume-checked")
        self.assertEqual(code, 1)
        self.assertEqual(result["error"]["code"], "writer_active")
        self.assertEqual(self.calls("terminal create"), [])

    def test_timeout_replays_same_worker_request(self):
        self.state(loseReceipt="orchestration worker-start")
        self.assertEqual(self.launch()[0], 0)
        calls = [item["argv"] for item in self.calls("orchestration worker-start")]
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1])
        request = calls[0][calls[0].index("--retry-request") + 1]
        self.assertEqual(str(UUID(request)), request)
        self.assertEqual(len(self.calls("orchestration request-show")), 1)
        self.assertEqual(len(self.calls("terminal create")), 1)

    def test_external_stop_closes_only_recorded_incarnation(self):
        self.assertEqual(self.launch()[0], 0)
        self.state(incarnation="other")
        self.assertEqual(self.invoke("stop")[1]["error"]["code"], "terminal_identity_mismatch")
        self.assertFalse(self.calls("terminal close"))
        self.state(incarnation="incarnation-one")
        code, result = self.invoke("stop")
        self.assertEqual(code, 0, result)
        self.assertEqual(self.calls("terminal close")[0]["argv"],
                         ["terminal", "close", "--terminal", "term_fixture", "--json"])
        self.assertEqual(len(self.calls("orchestration worker-stop")), 1)

    def test_retained_release_and_gate_scope(self):
        self.assertEqual(self.launch()[0], 0)
        self.assertEqual(self.invoke("gate-list")[1]["result"]["gates"][0]["id"], "gate_fixture")
        self.assertEqual(self.invoke("gate-resolve", "--gate", "other", "--resolution", "safe")[0], 1)
        self.assertEqual(self.invoke("gate-resolve", "--gate", "gate_fixture", "--resolution", "safe")[0], 0)
        self.state(settled=True)
        self.assertEqual(self.invoke("release")[0], 0)

    def test_release_respects_manual_keep_open(self):
        self.assertEqual(self.launch()[0], 0)
        self.state(settled=True, retainReason="user_requested")
        self.assertTrue(self.invoke("release")[1]["result"]["terminalRetained"])
        self.assertFalse(self.calls("terminal close"))

    def test_lost_unkeyed_create_refuses_second_terminal(self):
        self.state(loseCreate=True)
        self.assertEqual(self.launch()[0], 1)
        self.assertEqual(self.launch()[1]["error"]["code"], "reconciliation_required")
        self.assertEqual(len(self.calls("terminal create")), 1)
        self.state(unavailable=True)
        self.assertEqual(self.invoke("status")[1]["result"]["backend"], "orca")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--fake-orca":
        raise SystemExit(fake_orca(sys.argv[2:]))
    unittest.main()
