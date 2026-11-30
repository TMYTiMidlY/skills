#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Relay confirmed GitHub watcher batches from an Orca-managed terminal."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from uuid import uuid4

sys.dont_write_bytecode = True
from github_watch import WatchError, config as watch_config, parser as watch_parser, write_state, writer_lock
from orca_dispatch import (
    DispatchError, SCRIPTS, caller_identity, detect, digest, identifier, message_id, positive, read_ledger,
)

SKILL_ROOT = SCRIPTS.parent


def watcher(config, *flags):
    command = [sys.executable, str(SCRIPTS / "github_watch.py"), "--config", str(config), *flags]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, start_new_session=True) as child:
        try:
            stdout, _ = child.communicate()
        finally:
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGTERM)
                    child.wait(timeout=3)
                except ProcessLookupError:
                    pass
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    child.wait()
        if child.returncode:
            raise DispatchError("GitHub watcher failed; check its configuration and original cursor")
    if flags[0] == "--ack":
        return None
    try:
        result = json.loads(stdout)
    except ValueError:
        raise DispatchError("Invalid GitHub watcher receipt") from None
    if not isinstance(result, dict) or not isinstance(result.get("events"), list):
        raise DispatchError("Invalid GitHub watcher receipt")
    return result


def deliver(orca, outbox, path, sender, recipient, batch):
    entries = outbox.setdefault("batches", {})
    entry = entries.get(batch)
    if entry and entry.get("messageId"):
        return entry["messageId"]
    identity = caller_identity([sender])
    if entry and entry["sender"] != identity:
        raise DispatchError("An unresolved delivery belongs to the original Orca sender",
                            "reconciliation_required")
    if entry and entry["runtimeId"] != orca.runtime:
        raise DispatchError("Orca restarted with an unconfirmed delivery; reconcile the original request",
                            "reconciliation_required")
    if not entry:
        entries[batch] = {"requestId": str(uuid4()), "sender": identity, "runtimeId": orca.runtime}
        write_state(path, outbox)
    # The GitHub cursor remains the source of truth. Even private-only batches get a wake-up.
    body = json.dumps({"batch_id": batch}, ensure_ascii=True)
    command = ["orchestration", "send", "--to", recipient, "--from", sender,
               "--subject", "GitHub watcher batch", "--body-file", "-"]
    request = entries[batch]["requestId"]
    result = orca.mutation(command, request, body=body, replay=bool(entry))
    entries[batch]["messageId"] = message_id(result)
    write_state(path, outbox)
    return entries[batch]["messageId"]


def run(config, path, recipient, timeout, *, once=False):
    sender = identifier(os.environ.get("ORCA_TERMINAL_HANDLE"), "managed watcher terminal")
    if not sender.startswith("term_") or os.environ.get("ORCA_AGENT_SESSION_ID"):
        raise DispatchError("Run the watcher inside its dedicated Orca terminal")
    identifier(recipient, "Orca recipient")
    if not recipient.startswith(("term_", "orca_session_id:", "run:")) or sender == recipient:
        raise DispatchError("Provide an exact foreground terminal, Chat or Run mailbox")
    config = config.resolve(strict=True)
    cursor, _, _ = watch_config(watch_parser().parse_args(["--config", str(config)]))
    outbox_files = {path.resolve(), path.with_name(f"{path.name}.lock").resolve(),
                    path.with_name(f"{path.name}.tmp").resolve()}
    cursor_files = {cursor, cursor.with_name(f"{cursor.name}.lock"), cursor.with_name(f"{cursor.name}.tmp")}
    if cursor_files & outbox_files or config in outbox_files:
        raise DispatchError("Watcher config, cursor and outbox must use separate files")
    if path.parent.resolve().is_relative_to(SKILL_ROOT):
        raise DispatchError("Keep the watcher outbox outside the installed skill")
    config_hash = digest(config.read_text(encoding="utf-8"))
    _, orca = detect(Path.cwd(), timeout, pinned="orca")
    scope = {"route": orca.route, "config": str(config), "configHash": config_hash, "recipient": recipient}
    with writer_lock(path):
        outbox = read_ledger(path)
        if outbox.get("scope", scope) != scope:
            raise DispatchError("Outbox belongs to a different route, monitoring scope or recipient")
        outbox["scope"] = scope
        while True:
            orca.ready()
            if digest(config.read_text(encoding="utf-8")) != config_hash:
                raise DispatchError("Watcher configuration changed; reconcile before changing monitoring scope")
            result = watcher(config, "--once" if once else "--watch")
            batch = result.get("batch_id")
            if batch is None:
                if result["events"] or not once:
                    raise DispatchError("Watcher returned events without a durable batch ID")
                return
            identifier(batch, "GitHub watcher batch ID")
            orca.ready()
            receipt = deliver(orca, outbox, path, sender, recipient, batch)
            if digest(config.read_text(encoding="utf-8")) != config_hash:
                raise DispatchError("Watcher configuration changed; the delivered batch remains unacknowledged")
            watcher(config, "--ack", batch)
            entry = outbox["batches"][batch]
            if not entry.get("acked"):
                entry["acked"] = True
                write_state(path, outbox)
                print(json.dumps({"batch_id": batch, "messageId": receipt}), flush=True)
            if once:
                return


def interrupted(_signum, _frame):
    raise KeyboardInterrupt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--outbox", type=Path, required=True)
    parser.add_argument("--to", required=True, help="exact foreground terminal, Orca Chat or Run mailbox")
    parser.add_argument("--timeout", type=positive, default=90, help="Orca CLI timeout in seconds")
    parser.add_argument("--once", action="store_true", help="check at most one batch, with normal delivery and ack")
    args = parser.parse_args(argv)
    signal.signal(signal.SIGTERM, interrupted)
    try:
        run(args.config, args.outbox.absolute(), args.to, args.timeout, once=args.once)
    except KeyboardInterrupt:
        return 0
    except DispatchError as error:
        print(json.dumps({"error": {"code": error.code, "message": str(error)}}), file=sys.stderr)
        return 1
    except (OSError, ValueError, TypeError, KeyError, WatchError):
        print(json.dumps({"error": {"code": "local_failure", "message": "Could not process the watcher outbox"}}),
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
