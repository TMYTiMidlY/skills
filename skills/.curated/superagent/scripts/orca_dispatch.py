#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Dispatch one task through Orca or the existing Codex SDK dispatcher."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import stat
import subprocess
import sys
import time
import tomllib
from uuid import UUID, uuid4

sys.dont_write_bytecode = True
from github_watch import WatchError, write_state, writer_lock

SCRIPTS = Path(__file__).resolve().parent
ALIASES = frozenset({"tmy", "gth", "gyy", "ljy", "glm-agony", "glm-gsj", "glm-lxy",
                     "glm-yjm", "glm-zq", "glm-zsy", "kimi-ywj", "deepseek-flash", "mimo"})
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}")
UUID_TEXT = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
AUTH_ENV = ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN", "OPENAI_ACCESS_TOKEN",
            "OPENAI_BASE_URL", "OPENAI_ORGANIZATION", "OPENAI_PROJECT")
TERMINAL_MISSING = {"terminal_not_found", "stale_terminal_handle", "terminal_handle_stale"}
PERMISSION_LABELS = {
    ("danger-full-access", "never"): {"Full Access"},
    ("read-only", "never"): {"Read Only (never)"},
    ("read-only", "on-request"): {"Read Only (Ask for approval)"},
    ("workspace-write", "on-request"): {"Workspace (Ask for approval)", "Custom (workspace, Ask for approval)"},
}


class DispatchError(Exception):
    def __init__(self, message, code="dispatch_error"):
        super().__init__(message)
        self.code = code


class OrcaError(DispatchError):
    def __init__(self, code):
        super().__init__(f"Orca command failed ({code})", code)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def object_field(row, name):
    value = row.get(name)
    return value if isinstance(value, dict) else {}


def pick(row, *keys):
    return {key: row[key] for key in keys if key in row}


def identifier(value, what):
    if not isinstance(value, str) or TOKEN.fullmatch(value) is None:
        raise DispatchError(f"Missing or invalid {what}")
    return value


def execute(argv, *, timeout, cwd=None, body=None, env=None):
    try:
        process = subprocess.run(argv, input=body, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 text=True, cwd=cwd, env=env, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        raise OrcaError("runtime_timeout") from None
    except OSError:
        raise OrcaError("command_unavailable") from None
    try:
        document = json.loads(process.stdout)
    except (ValueError, UnicodeError):
        raise OrcaError("invalid_receipt") from None
    if not isinstance(document, dict):
        raise OrcaError("invalid_receipt")
    return document


class Orca:
    def __init__(self, executable, cwd, timeout):
        self.executable = executable
        self.cwd = cwd
        self.timeout = timeout
        self.runtime = None
        self.route = digest([str(executable), socket.gethostname(), *(
            os.environ.get(key) for key in ("ORCA_USER_DATA_PATH", "ORCA_ENVIRONMENT", "ORCA_PAIRING_CODE"))])

    def call(self, *args, body=None, full=False, allow_runtime_change=False):
        flags = ["--full"] if full else []
        doc = execute([str(self.executable), *args, *flags, "--json"], timeout=self.timeout,
                      cwd=self.cwd, body=body)
        observed = object_field(doc, "_meta").get("runtimeId")
        if self.runtime and observed and observed != self.runtime and not allow_runtime_change:
            raise OrcaError("runtime_changed")
        if doc.get("ok") is not True:
            code = object_field(doc, "error").get("code")
            raise OrcaError(code if isinstance(code, str) and re.fullmatch(r"[a-z_]{1,80}", code)
                            else "invalid_receipt")
        result = doc.get("result")
        if not isinstance(result, dict):
            raise OrcaError("invalid_receipt")
        return result

    def ready(self):
        status = self.call("status", allow_runtime_change=True)
        runtime = object_field(status, "runtime")
        if runtime.get("reachable") is not True or runtime.get("state") != "ready":
            raise OrcaError("runtime_not_ready")
        self.runtime = identifier(runtime.get("runtimeId"), "Orca runtime ID")
        return self.runtime

    def mutation(self, args, request, *, body=None, replay=False):
        # The tagged CLI passes --retry-request as the RPC mutation key even on the first call.
        for recovering in ((True,) if replay else (False, True)):
            if recovering:
                known = self.call("orchestration", "request-show", "--request", request, full=True)
                if known.get("requestId") != request or known.get("state") not in {"pending", "completed"}:
                    raise DispatchError("Orca has no conclusive request record; reconcile the original operation",
                                        "reconciliation_required")
            try:
                return self.call(*args, "--retry-request", request, body=body, full=True)
            except OrcaError as exc:
                if recovering or exc.code not in {"runtime_timeout", "runtime_unavailable", "invalid_receipt"}:
                    raise
        raise AssertionError("mutation attempt missing")


def detect(cwd, timeout, pinned=None, *, workspace=False):
    mode = os.environ.get("SUPERAGENT_BACKEND", "auto")
    if mode not in {"auto", "orca", "sdk"}:
        raise DispatchError("SUPERAGENT_BACKEND must be auto, orca or sdk")
    if pinned and mode not in {"auto", pinned}:
        raise DispatchError("Task already has a different controller; reconcile before handing it off")
    mode = pinned or mode
    if mode == "sdk":
        return {"backend": "sdk", "reason": "explicit_or_recorded"}, None
    entry = os.environ.get("ORCA_CLI_COMMAND")
    if not entry and mode == "orca":
        entry = os.environ.get("SUPERAGENT_ORCA_CLI")
        if entry and not Path(entry).is_absolute():
            raise DispatchError("SUPERAGENT_ORCA_CLI must name an absolute executable")
    resolved = shutil.which(entry) if entry else None
    reason = "no_orca_context" if not entry else "orca_executable_unavailable"
    if resolved:
        client = Orca(Path(resolved).absolute(), cwd, timeout)
        try:
            runtime = client.ready()
            if workspace:
                target = object_field(client.call("worktree", "show", "--worktree", f"path:{cwd}"), "worktree")
                if target.get("path") != str(cwd) or target.get("isArchived") or not target.get("id"):
                    raise OrcaError("workspace_unavailable")
            return {"backend": "orca", "runtimeId": runtime}, client
        except DispatchError as exc:
            reason = exc.code
    if mode == "orca":
        raise DispatchError(f"Orca backend unavailable ({reason})", reason)
    return {"backend": "sdk", "reason": reason}, None


def read_ledger(path):
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        return {"version": 1}
    with os.fdopen(fd, encoding="utf-8") as stream:
        metadata = os.fstat(stream.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077:
            raise DispatchError("Ledger must be an owner-only regular file")
        data = json.load(stream)
    if not isinstance(data, dict) or data.get("version") != 1:
        raise DispatchError("Unexpected ledger format")
    return data


def account(args, *, orca):
    # A registered alias is required even when the SDK runs it. There is no default-account fallback.
    registry = args.registry
    try:
        with registry.open("rb") as stream:
            row = tomllib.load(stream)[args.account]
        if (registry.parent / f"handoff-{args.account}.json").exists():
            raise DispatchError("Account handoff is in progress")
        configured_home = Path(row["home"])
        if not configured_home.is_absolute():
            raise ValueError
        home = configured_home.resolve(strict=True)
        kind = row["kind"]
        account_id = None
        expected_kind = {"tmy": "system", "gth": "orca-managed", "gyy": "orca-managed",
                         "ljy": "orca-managed"}.get(args.account, "provider")
        if kind != expected_kind:
            raise ValueError
        if kind == "orca-managed":
            account_id = str(UUID(row["orca_account_id"]))
            root = Path(row["orca_user_data"])
            if not root.is_absolute() or home != root.resolve() / "codex-accounts" / account_id / "home":
                raise ValueError
            markers = (home / ".orca-managed-home", home / ".orca-managed-home-linked")
            marker = next((path for path in markers if path.exists() or path.is_symlink()), None)
            if not marker or not stat.S_ISREG(marker.lstat().st_mode) or marker.read_text().strip() != account_id:
                raise ValueError
        required = home / ("config.toml" if kind == "provider" else "auth.json")
        if not stat.S_ISREG(required.lstat().st_mode):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise DispatchError("Account registry, home, or ownership proof is invalid") from None
    codex = args.codex_bin.absolute()
    wrapper = codex if args.account == "tmy" else args.wrapper_dir.absolute() / f"codex-{args.account}"
    if not os.access(codex, os.X_OK) or orca and not os.access(wrapper, os.X_OK):
        raise DispatchError("Codex binary or the exact account wrapper is unavailable")
    return {"alias": args.account, "home": str(home), "kind": kind, "accountId": account_id,
            "wrapper": str(wrapper), "codex": str(codex)}


def process_stat(pid):
    data = (Path("/proc") / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()
    return data[19]


def terminal_process(root, expected, cwd):
    """Find the real executable under this PTY and return only its identity and home check."""
    children = [root]
    matches = []
    binary = Path(expected["codex"]).resolve()
    for pid in children:
        proc = Path("/proc") / str(pid)
        try:
            direct = (proc / "task" / str(pid) / "children").read_text().split()
            children.extend(int(child) for child in direct)
            generation = process_stat(pid)
            if (proc / "exe").resolve(strict=True) != binary or (proc / "cwd").resolve(strict=True) != cwd:
                continue
            environment = (proc / "environ").read_bytes().split(b"\0")
            homes = [Path(os.fsdecode(item.partition(b"=")[2])).resolve() for item in environment
                     if item.startswith(b"CODEX_HOME=")]
            if process_stat(pid) != generation:
                continue
            if homes != [Path(expected["home"])]:
                raise DispatchError("Running Codex process has an unexpected CODEX_HOME", "account_mismatch")
            matches.append({"pid": pid, "generation": generation, "homeVerified": True})
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    if len(matches) > 1:
        raise DispatchError("More than one Codex process matches the terminal")
    return matches[0] if matches else None


def terminal_identity(orca, terminal, cwd):
    current = object_field(orca.call("terminal", "show", "--terminal", terminal["handle"]), "terminal")
    keys = ("handle", "incarnationId", "worktreeId", "executionHostId")
    if any(not current.get(key) or current[key] != terminal[key] for key in keys):
        raise DispatchError("Terminal ownership or incarnation changed", "terminal_identity_mismatch")
    if not current.get("worktreePath") or Path(current["worktreePath"]).resolve() != cwd:
        raise DispatchError("Terminal workspace does not match the registered working directory")
    return current


def codex_status(orca, terminal, expected, cwd, thread, model, sandbox, approval, wait):
    deadline = time.monotonic() + wait
    process = None
    status_requested = False
    handle = terminal["handle"]
    root = terminal["processId"]
    while time.monotonic() < deadline:
        live = terminal_identity(orca, terminal, cwd)
        if live.get("connected") is not True or live.get("writable") is not True:
            raise DispatchError("Candidate terminal is disconnected or cannot accept input")
        if process_stat(root) != terminal["rootGeneration"]:
            raise DispatchError("Candidate terminal PID was reused")
        observed = terminal_process(root, expected, cwd)
        if process and process != observed:
            raise DispatchError("Codex process changed during admission")
        process = observed
        screen = object_field(orca.call("terminal", "read", "--terminal", handle, "--screen", "--limit", "120"),
                              "terminal")
        output = "\n".join(screen.get("tail", [])) if screen.get("source") == "screen" else ""
        if process and status_requested:
            permissions = re.findall(r"Permissions:\s*([^│\r\n]+)", output)
            sessions = re.findall(rf"Session:\s*({UUID_TEXT.pattern})\b", output)
            if permissions and sessions:
                actual = permissions[-1].strip()
                if actual not in PERMISSION_LABELS[sandbox, approval]:
                    raise DispatchError("Codex /status permissions differ from the authorized policy",
                                        "policy_mismatch")
                if thread and sessions[-1] != thread:
                    raise DispatchError("Codex resumed a different thread", "thread_mismatch")
                if model and not re.search(rf"(?m)Model:\s*{re.escape(model)}(?:\s|│|$)", output):
                    raise DispatchError("Codex /status model differs from the requested model")
                return {**process, "threadId": sessions[-1], "sandbox": sandbox, "approval": approval}
        if process and not status_requested and ("? for shortcuts" in output or "Ask Codex" in output):
            # This is this adapter's private candidate, before it is assigned to any worker.
            orca.call("terminal", "send", "--terminal", handle, "--text", "/status", "--enter")
            status_requested = True
        time.sleep(0.25)
    raise DispatchError("Could not verify Codex process, session and effective permissions before dispatch",
                        "admission_unverified")


def caller(args):
    handle = args.sender or os.environ.get("ORCA_TERMINAL_HANDLE")
    if args.sender or handle and not os.environ.get("ORCA_AGENT_SESSION_ID"):
        return ["--from", identifier(handle, "Orca sender")]
    if os.environ.get("ORCA_AGENT_SESSION_ID"):
        return []
    raise DispatchError("Orca caller missing; run in its own terminal or Chat, or supply --from")


def caller_identity(flags):
    return digest([flags, os.environ.get("ORCA_AGENT_SESSION_ID"), os.environ.get("ORCA_PANE_KEY")])


def attempt(ledger, path, orca, verb, command, body=None, *, sender=None):
    pending = ledger.get("pending")
    identity = digest([verb, command, body, sender])
    if pending:
        if pending.get("operation") != verb or pending.get("fingerprint") != identity:
            raise DispatchError("Another operation is unresolved; repeat the exact original command",
                                "reconciliation_required")
        if pending["runtimeId"] != orca.runtime:
            # A different runtime can replay a durable receipt, but must prove it has that record first.
            if not ledger.get("runId"):
                raise DispatchError("Runtime changed before the Run could be identified",
                                    "reconciliation_required")
    else:
        ledger["pending"] = {"operation": verb, "fingerprint": identity, "requestId": str(uuid4()),
                             "runtimeId": orca.runtime}
        write_state(path, ledger)
    return orca.mutation(command, ledger["pending"]["requestId"], body=body, replay=bool(pending))


def settle(ledger, path, receipt):
    ledger["receipt"] = receipt
    ledger.pop("pending", None)
    write_state(path, ledger)
    return receipt


def verify_scope(orca, ledger):
    if ledger.get("route") != orca.route:
        raise DispatchError("Task is bound to another Orca route")
    if ledger.get("runtimeId") != orca.runtime:
        run_id = ledger.get("runId")
        if not run_id:
            raise DispatchError("Runtime changed before the Run could be verified", "reconciliation_required")
        result = orca.call("orchestration", "run-show", "--id", run_id, full=True)
        if object_field(result, "run").get("id") != run_id:
            raise DispatchError("The current runtime could not prove ownership of the recorded Run")


def recorded_process_live(terminal):
    for pid_key, generation_key in (("processId", "rootGeneration"), ("pid", "generation")):
        if pid_key not in terminal:
            continue
        try:
            if process_stat(terminal[pid_key]) == terminal.get(generation_key):
                return True
        except (FileNotFoundError, ProcessLookupError):
            pass
    return False


def writer_idle(home, thread):
    if not thread or not UUID_TEXT.fullmatch(thread):
        return False
    import fcntl
    lock = Path(home) / "thread-writer-locks" / f"{thread}.lock"
    try:
        fd = os.open(lock, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        return True
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False
    finally:
        os.close(fd)


def close_owned(orca, ledger, path):
    terminal = ledger.get("terminal")
    if not terminal or terminal.get("owned") is not True or terminal.get("executionHostId") != "local":
        raise DispatchError("No owned local terminal is registered; no terminal was closed")
    if terminal.get("bootId") != Path("/proc/sys/kernel/random/boot_id").read_text().strip():
        raise DispatchError("Terminal belongs to a previous OS boot; reconcile before closing")
    try:
        terminal_identity(orca, terminal, Path(ledger["cwd"]))
    except OrcaError as exc:
        if exc.code not in TERMINAL_MISSING or recorded_process_live(terminal):
            raise
    else:
        result = orca.call("terminal", "close", "--terminal", terminal["handle"])
        closed = object_field(result, "close")
        if closed.get("handle") != terminal["handle"] or not closed.get("ptyKilled"):
            raise DispatchError("Orca did not confirm closing the exact terminal", "exit_unverified")
    deadline = time.monotonic() + 5
    while recorded_process_live(terminal) and time.monotonic() < deadline:
        time.sleep(0.1)
    if recorded_process_live(terminal):
        raise DispatchError("The recorded Codex or PTY process is still alive", "exit_unverified")
    try:
        terminal_identity(orca, terminal, Path(ledger["cwd"]))
    except OrcaError as exc:
        if exc.code not in TERMINAL_MISSING:
            raise
    else:
        raise DispatchError("Orca still exposes the closed terminal", "exit_unverified")
    terminal["closed"] = True
    write_state(path, ledger)


def prepare_terminal(orca, ledger, path, args, expected, thread):
    cwd = args.cwd
    terminal = ledger.get("terminal")
    if not terminal or terminal.get("closed"):
        if ledger.get("creatingTerminal"):
            raise DispatchError("Terminal creation has no receipt; inspect the recorded title in the exact workspace",
                                "reconciliation_required")
        if thread and not writer_idle(expected["home"], thread):
            raise DispatchError("The original Codex thread still has a writer", "writer_active")
        title = f"superagent-{uuid4().hex}"
        ledger["creatingTerminal"] = {"title": title, "runtimeId": orca.runtime}
        write_state(path, ledger)
        command = ["env", *(part for key in AUTH_ENV for part in ("-u", key)),
                   f"CODEX_HOME={expected['home']}", expected["wrapper"], "--no-daemon",
                   "--sandbox", args.sandbox, "--ask-for-approval", args.approval_policy]
        if args.model:
            command.extend(["--model", args.model])
        if args.effort:
            command.extend(["--config", f"model_reasoning_effort={json.dumps(args.effort)}"])
        if thread:
            command.extend(["resume", thread])
        result = orca.call("terminal", "create", "--worktree", f"path:{cwd}", "--title", title,
                           "--command", "exec " + shlex.join(command))
        created = object_field(result, "terminal")
        terminal = pick(created, "handle", "incarnationId", "worktreeId", "executionHostId", "processId")
        identifier(terminal.get("handle"), "terminal handle")
        identifier(terminal.get("incarnationId"), "terminal incarnation")
        if terminal.get("executionHostId") != "local" or not terminal.get("worktreeId"):
            raise DispatchError("Terminal receipt lacks local ownership proof", "reconciliation_required")
        terminal.update(owned=True, bootId=Path("/proc/sys/kernel/random/boot_id").read_text().strip())
        ledger["terminal"] = terminal
        ledger.pop("creatingTerminal")
        write_state(path, ledger)
    try:
        root = terminal.get("processId")
        if type(root) is not int or root < 2:
            raise DispatchError("Terminal receipt lacks a local process ID")
        if "rootGeneration" not in terminal:
            terminal["rootGeneration"] = process_stat(root)
            write_state(path, ledger)
        terminal.update(codex_status(orca, terminal, expected, cwd, thread, args.model, args.sandbox,
                                     args.approval_policy, args.ready_timeout))
        write_state(path, ledger)
    except (DispatchError, OSError) as error:
        try:
            close_owned(orca, ledger, path)
        except (DispatchError, OSError):
            raise DispatchError("Admission failed and terminal cleanup requires reconciliation",
                                "reconciliation_required") from None
        ledger["phase"] = "closed"
        write_state(path, ledger)
        raise error


def start_orca(orca, ledger, path, args, expected, thread, prompt):
    if sys.platform != "linux" or os.environ.get("ORCA_PAIRING_CODE") or os.environ.get("ORCA_ENVIRONMENT") not in {None, "", "local"}:
        raise DispatchError("Account-pinned dispatch requires the local Linux Orca execution host")
    if (args.sandbox, args.approval_policy) not in PERMISSION_LABELS:
        raise DispatchError("Specify an explicit supported sandbox and approval policy pair")
    sender = caller(args)
    run_id = ledger.get("runId")
    if not run_id:
        raise DispatchError("Provide the authorized Run with --run before dispatching")
    proof = orca.call("orchestration", "run-show", "--id", run_id, full=True)
    if object_field(proof, "run").get("id") != run_id:
        raise DispatchError("Could not verify the authorized Run")
    if not ledger.get("pending"):
        prepare_terminal(orca, ledger, path, args, expected, thread)
    terminal = ledger["terminal"]
    command = ["orchestration", "worker-start", "--run", run_id, "--terminal", terminal["handle"],
               "--spec-file", "-", *sender]
    result = attempt(ledger, path, orca, args.action, command, prompt, sender=caller_identity(sender))
    receipt = pick(result, "state", "stage", "failedStage", "turnStart", "runId", "taskId", "dispatchId")
    if result.get("runId") != run_id or not result.get("dispatchId") or not result.get("taskId"):
        raise DispatchError("Worker receipt did not prove its Run, Task and Dispatch", "reconciliation_required")
    ledger.update(dispatchId=identifier(result["dispatchId"], "Dispatch ID"),
                  taskId=identifier(result["taskId"], "Task ID"), threadId=terminal["threadId"],
                  phase="running" if result.get("state") == "ready" else "dispatch_unconfirmed")
    if result.get("state") == "failed":
        ledger["phase"] = "failed"
    if result.get("state") == "ready" and result.get("turnStart") == "failed":
        ledger["phase"] = "failed"
    result = settle(ledger, path, receipt)
    return {**result, "threadId": ledger["threadId"], "terminal": terminal["handle"],
            "homeVerified": terminal.get("homeVerified"), "phase": ledger["phase"]}


def sdk_result(ledger):
    receipt = Path(ledger["sdkReceipt"])
    if not receipt.is_file():
        raise DispatchError("SDK attempt has no receipt; reconcile its original writer",
                            "reconciliation_required")
    with receipt.open(encoding="utf-8") as stream:
        result = json.load(stream)
    if not isinstance(result, dict) or not isinstance(result.get("status"), str):
        raise DispatchError("Invalid SDK receipt")
    return result


def start_sdk(ledger, path, args, expected, thread, prompt):
    if args.approval_policy not in {None, "never", "auto-review"}:
        raise DispatchError("The SDK dispatcher accepts approval policy never or auto-review")
    fingerprint = digest([args.action, thread, prompt, args.sandbox, args.approval_policy, args.model, args.effort])
    pending = ledger.get("pending")
    if pending:
        if pending.get("fingerprint") != fingerprint:
            raise DispatchError("Another SDK operation is unresolved", "reconciliation_required")
    else:
        uv = shutil.which("uv")
        if not uv:
            raise DispatchError("uv is required to run the existing SDK dispatcher")
        ledger["pending"] = {"operation": args.action, "fingerprint": fingerprint}
        ledger["sdkReceipt"] = str(path.with_name(f"{path.name}.sdk-{uuid4().hex}.json"))
        write_state(path, ledger)
        command = [uv, "run", str(SCRIPTS / "codex_dispatch.py"), "run", "--cwd", str(args.cwd),
                   "--codex-home", expected["home"], "--codex-bin", expected["codex"],
                   "--prompt-file", "/dev/stdin", "--receipt-json", ledger["sdkReceipt"]]
        for flag, value in (("--resume-thread", thread), ("--sandbox", args.sandbox),
                            ("--approval-policy", args.approval_policy), ("--model", args.model), ("--effort", args.effort)):
            if value is not None:
                command.extend([flag, value])
        environment = {key: value for key, value in os.environ.items() if key not in AUTH_ENV}
        subprocess.run(command, input=prompt, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       cwd=args.cwd, env=environment, text=True, check=False)
    receipt = pick(sdk_result(ledger), "thread_id", "turn_id", "status", "actual_model")
    if thread and receipt.get("thread_id") != thread:
        raise DispatchError("SDK receipt does not match the original thread", "thread_mismatch")
    ledger.update(threadId=receipt.get("thread_id"), phase="closed")
    return settle(ledger, path, receipt)


def start_task(ledger, path, args, orca, decision):
    expected = account(args, orca=bool(orca))
    thread = args.thread if args.action == "resume" else None
    if args.action == "resume":
        if not args.resume_checked or not args.sandbox or not args.approval_policy:
            raise DispatchError("Resume requires checked writer, goal and queue, plus explicit permissions")
    if ledger.get("backend"):
        if str(args.cwd) != ledger["cwd"] or expected != ledger["account"]:
            raise DispatchError("Task is already bound to another account or workspace")
        if args.run and ledger.get("runId") != args.run:
            raise DispatchError("Task is already bound to another Run")
        if thread and ledger.get("threadId") not in {None, thread}:
            raise DispatchError("A different Codex thread cannot resume this task")
        if ledger.get("phase") in {"running", "dispatch_unconfirmed", "failed"}:
            raise DispatchError("Inspect and settle the current Dispatch before resuming")
        if args.action == "start" and ledger.get("threadId"):
            raise DispatchError("Task already has a thread; use resume or a new task ledger")
    prompt = args.prompt_file.read_text(encoding="utf-8")
    if not prompt.strip():
        raise DispatchError("Prompt file is empty")
    admitted = digest([args.action, thread, prompt, args.sandbox, args.approval_policy, args.model, args.effort])
    if ledger.get("pending") or ledger.get("creatingTerminal") or ledger.get("terminal", {}).get("closed") is False:
        if ledger.get("admission") != admitted:
            raise DispatchError("Repeat the original launch arguments while admission is unresolved")
    if orca:
        run_id = ledger.get("runId") or args.run
        identifier(run_id, "authorized Run ID (--run)")
    else:
        run_id = None
    if not ledger.get("backend"):
        ledger.update(backend=decision["backend"], backendReason=decision.get("reason"),
                      cwd=str(args.cwd), account=expected, runId=run_id, phase="preparing")
        if orca:
            ledger.update(route=orca.route, runtimeId=orca.runtime)
    elif ledger.get("phase") == "closed" and not ledger.get("pending"):
        for field in ("dispatchId", "taskId", "receipt", "cleanup"):
            ledger.pop(field, None)
        ledger["phase"] = "preparing"
    ledger["admission"] = admitted
    write_state(path, ledger)
    if orca:
        return start_orca(orca, ledger, path, args, expected, thread, prompt)
    return start_sdk(ledger, path, args, expected, thread, prompt)


def worker_show(orca, ledger):
    result = orca.call("orchestration", "worker-show", "--dispatch", ledger["dispatchId"])
    if result.get("dispatchId") != ledger["dispatchId"] or result.get("runId") != ledger["runId"]:
        raise DispatchError("Worker identity does not match the registered Run and Dispatch")
    return result


def stop_or_release(orca, ledger, path, action):
    terminal = ledger.get("terminal", {})
    if terminal.get("closed") and ledger.get("phase") == "closed":
        return {"state": "closed", "terminal": terminal["handle"]}
    if not ledger.get("dispatchId"):
        if ledger.get("pending") or ledger.get("creatingTerminal") or action == "release":
            raise DispatchError("Dispatch or terminal creation must be reconciled before cleanup")
        close_owned(orca, ledger, path)
        ledger["phase"] = "closed"
        return settle(ledger, path, {"state": "closed", "terminal": terminal["handle"]})
    cleanup = ledger.get("cleanup")
    if cleanup and cleanup["operation"] != action:
        raise DispatchError("Finish the previous cleanup operation before changing it")
    if not cleanup:
        result = attempt(ledger, path, orca, action, ["orchestration", f"worker-{action}",
                         "--dispatch", ledger["dispatchId"]])
        if result.get("dispatchId") != ledger["dispatchId"]:
            raise DispatchError("Cleanup receipt does not match the recorded Dispatch")
        external = (action == "stop" and result.get("state") == "stop_unknown"
                    and result.get("processAction") == "none"
                    and result.get("lastError") == "The worker terminal is external; no terminal was closed.")
        cleanup = {"operation": action, "state": result.get("state"), "external": external,
                   "processAction": result.get("processAction")}
        if action == "release" and cleanup["state"] == "retained":
            if result.get("reason") != "external_terminal":
                return settle(ledger, path, {**cleanup, "terminalRetained": True})
            cleanup["external"] = True
        ledger["cleanup"] = cleanup
        settle(ledger, path, cleanup)
    if not terminal.get("closed") and cleanup["external"]:
        worker = worker_show(orca, ledger)
        handle = worker.get("terminal")
        if isinstance(handle, dict):
            handle = handle.get("handle")
        if not terminal.get("handle") or handle != terminal["handle"]:
            raise DispatchError("Orca did not prove the Dispatch owns the recorded terminal")
        if action == "release" and worker.get("activity") in {"working", "needs_input"}:
            raise DispatchError("Settled worker still has activity; inspect before release")
        close_owned(orca, ledger, path)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        worker = worker_show(orca, ledger)
        if (worker.get("liveness") == "exited" and not recorded_process_live(terminal)
                and writer_idle(ledger["account"]["home"], ledger["threadId"])):
            break
        time.sleep(0.2)
    else:
        raise DispatchError("Worker or recorded process exit is unverified", "exit_unverified")
    terminal["closed"] = True
    ledger["phase"] = "closed"
    ledger.pop("cleanup", None)
    return settle(ledger, path, {**cleanup, "state": "closed", "terminal": terminal.get("handle")})


def message_id(result):
    value = object_field(result, "message").get("id") or object_field(result, "relay").get("messageId")
    return identifier(value, "Orca message receipt ID")


def control(ledger, path, args, orca):
    action = args.action
    if action == "status":
        result = pick(ledger, "phase", "runId", "taskId", "dispatchId", "threadId", "account",
                      "terminal", "pending", "creatingTerminal", "receipt", "cleanup", "backendReason")
        if orca and ledger.get("dispatchId"):
            result["worker"] = pick(worker_show(orca, ledger), "state", "stage", "liveness", "activity",
                                    "lastActivity", "terminalState")
        elif ledger["backend"] == "sdk" and ledger.get("sdkReceipt"):
            if Path(ledger["sdkReceipt"]).is_file():
                result["sdk"] = pick(sdk_result(ledger), "thread_id", "turn_id", "status", "actual_model")
        return result
    if action == "read":
        if not orca:
            text = sdk_result(ledger).get("final_message", "")
            return {"text": text[-args.limit * 1024:]}
        command = ["orchestration", "worker-read", "--dispatch", ledger["dispatchId"], "--source", args.source,
                   "--limit", str(args.limit)]
        if args.cursor is not None:
            command.extend(["--cursor", args.cursor])
        return orca.call(*command, full=True)
    if not orca:
        raise DispatchError("This operation belongs to Orca; use the existing SDK or fleet controller")
    if action in {"stop", "release"}:
        return stop_or_release(orca, ledger, path, action)
    if action == "gate-list":
        command = ["orchestration", "gate-list", "--run", ledger["runId"]]
        if ledger.get("taskId"):
            command.extend(["--task", ledger["taskId"]])
        return orca.call(*command, full=True)
    sender = caller(args)
    if ledger.get("cleanup"):
        raise DispatchError("Worker cleanup is in progress")
    if action == "gate-resolve":
        available = control(ledger, path, argparse.Namespace(action="gate-list"), orca)
        gate = next((item for item in available.get("gates", []) if item.get("id") == args.gate), None)
        if gate is None:
            raise DispatchError("Gate is outside the registered Run or Task")
        result = attempt(ledger, path, orca, action, ["orchestration", "gate-resolve", "--id", args.gate,
                         "--resolution", args.resolution, *sender], sender=caller_identity(sender))
        proved = object_field(result, "gate")
        if proved.get("id") != args.gate or proved.get("status") != "resolved":
            raise DispatchError("Gate resolution has no confirming receipt")
        return settle(ledger, path, pick(proved, "id", "status", "task_id"))
    worker = worker_show(orca, ledger)
    terminal = ledger["terminal"]
    if not ledger.get("pending"):
        if worker.get("liveness") != "live" or worker.get("terminal") != terminal["handle"]:
            raise DispatchError("Worker is no longer live on the registered terminal; recover its thread explicitly")
        terminal_identity(orca, terminal, Path(ledger["cwd"]))
    # Direct terminal mail prevents dispatch-address follow-up from reopening on a different account.
    command = ["orchestration", "send", "--to", terminal["handle"], "--run", ledger["runId"],
               "--subject", args.subject, "--body-file", "-", *sender]
    body = args.body_file.read_text(encoding="utf-8")
    identity = digest([caller_identity(sender), args.message_key])
    sent = ledger.setdefault("sent", {})
    message_key = digest([command, body, identity])
    if message_key in sent and not ledger.get("pending"):
        return {"messageId": sent[message_key], "replayed": True}
    result = attempt(ledger, path, orca, action, command, body, sender=identity)
    sent[message_key] = message_id(result)
    return settle(ledger, path, {"messageId": sent[message_key]})


def positive(value):
    number = float(value)
    if not 0 < number < 86400:
        raise argparse.ArgumentTypeError("expected seconds between 0 and 86400")
    return number


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ledger", type=Path, help="one durable, private JSON ledger per task")
    cli.add_argument("--timeout", type=positive, default=90, help="Orca CLI timeout in seconds")
    cli.add_argument("--from", dest="sender", help="exact sender handle, when outside an injected caller")
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("detect").add_argument("--cwd", type=Path, default=Path.cwd())
    for name in ("start", "resume"):
        child = commands.add_parser(name)
        child.add_argument("--account", choices=sorted(ALIASES), required=True)
        child.add_argument("--cwd", type=Path, required=True)
        child.add_argument("--prompt-file", type=Path, required=True)
        child.add_argument("--run")
        child.add_argument("--registry", type=Path, default=Path.home()/".config/codex-entrypoints/accounts.toml")
        child.add_argument("--wrapper-dir", type=Path, default=Path.home()/".local/bin")
        child.add_argument("--codex-bin", type=Path, default=Path.home()/".local/bin/codex")
        child.add_argument("--sandbox", choices=("danger-full-access", "workspace-write", "read-only"))
        child.add_argument("--approval-policy", choices=("never", "on-request", "auto-review"))
        child.add_argument("--model")
        child.add_argument("--effort", choices=("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"))
        child.add_argument("--ready-timeout", type=positive, default=30)
        if name == "resume":
            child.add_argument("--thread", type=lambda raw: str(UUID(raw)), required=True)
            child.add_argument("--resume-checked", action="store_true", help="original writer, goal and queue verified")
    for name in ("status", "stop", "release", "gate-list"):
        commands.add_parser(name)
    read = commands.add_parser("read")
    read.add_argument("--limit", type=int, choices=range(1, 201), default=40, metavar="1..200")
    read.add_argument("--source", choices=("auto", "terminal", "transcript"), default="auto")
    read.add_argument("--cursor")
    send = commands.add_parser("send")
    send.add_argument("--subject", required=True)
    send.add_argument("--body-file", type=Path, required=True)
    send.add_argument("--message-key", help="distinguish two intentional sends with identical subject and body")
    gate = commands.add_parser("gate-resolve")
    gate.add_argument("--gate", required=True)
    gate.add_argument("--resolution", required=True)
    return cli


def run(args):
    if args.action == "detect":
        decision, _ = detect(args.cwd.resolve(strict=True), args.timeout, workspace=True)
        return decision
    if args.ledger is None:
        raise DispatchError("This operation requires --ledger")
    path = args.ledger.absolute()
    if path.parent.resolve().is_relative_to(SCRIPTS.parent):
        raise DispatchError("Keep the task ledger outside the installed skill")
    with writer_lock(path):
        ledger = read_ledger(path)
        launching = args.action in {"start", "resume"}
        if not launching and not ledger.get("backend"):
            raise DispatchError("This task ledger has no registered controller")
        cwd = Path(ledger["cwd"]) if "cwd" in ledger else args.cwd.resolve(strict=True)
        if launching:
            args.cwd = args.cwd.resolve(strict=True)
            if not args.cwd.is_dir():
                raise DispatchError("--cwd must be a directory")
        try:
            decision, orca = detect(cwd, args.timeout, ledger.get("backend"), workspace=launching)
            if orca and ledger.get("backend"):
                verify_scope(orca, ledger)
        except DispatchError as error:
            if args.action == "status" and ledger.get("backend") == "orca":
                return {"backend": "orca", "reachable": False, "reason": error.code,
                        **pick(ledger, "phase", "runId", "dispatchId", "pending", "creatingTerminal", "cleanup")}
            raise
        result = (start_task(ledger, path, args, orca, decision) if launching
                  else control(ledger, path, args, orca))
        return {"backend": decision["backend"], **result}


def main(argv=None):
    try:
        args = parser().parse_args(argv)
        result = run(args)
        okay = result.get("phase") not in {"failed", "dispatch_unconfirmed"} or args.action == "status"
        if args.action in {"start", "resume"} and result.get("backend") == "sdk":
            okay = result.get("status") == "completed"
        print(json.dumps({"ok": okay, "result": result}, ensure_ascii=False))
        return 0 if okay else 1
    except DispatchError as error:
        print(json.dumps({"ok": False, "error": {"code": error.code, "message": str(error)}}))
        return 1
    except (OSError, ValueError, RuntimeError, WatchError, KeyError, TypeError):
        print(json.dumps({"ok": False, "error": {"code": "local_failure",
                                                  "message": "Could not read, validate or update local task state"}}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
