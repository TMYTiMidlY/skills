#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Poll GitHub without a model and stage one durable batch for delivery."""
from __future__ import annotations

import argparse
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import urlencode, urlsplit
from uuid import uuid4


REPO = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+")
LOGIN = re.compile(r"[A-Za-z0-9-]{1,39}(?:\[bot\])?")
TIMESTAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
SHA = re.compile(r"[0-9a-f]{40}")
PROJECT_ID = re.compile(r"[A-Za-z0-9_+=/-]{1,128}")
KINDS = ("issue", "pull_request")
STATES = ("open", "closed", "merged")
CONCLUSIONS = {
    "action_required", "cancelled", "error", "failure", "neutral",
    "skipped", "stale", "startup_failure", "success", "timed_out",
}
TIMING = {
    "interval": 30, "timeout": 25, "max_attempts": 4,
    "backoff_initial": 1, "backoff_max": 30, "overlap": 120,
}
FILTERS = {
    "ignore_authors": str, "ignore_comment_ids": int, "ignore_comment_contains": str,
}
REPO_LISTS = ("numbers", "checks", "run_ids")
PROJECT_QUERY = """
query($id: ID!, $cursor: String, $field: String!) {
  node(id: $id) {
    ... on ProjectV2 {
      public
      field(name: $field) { __typename }
      items(first: 100, after: $cursor) {
        pageInfo { hasNextPage endCursor }
        nodes {
          updatedAt
          content {
            __typename
            ... on Issue { number repository { nameWithOwner } }
            ... on PullRequest { number repository { nameWithOwner } }
          }
          fieldValueByName(name: $field) {
            ... on ProjectV2ItemFieldSingleSelectValue { optionId updatedAt }
          }
        }
      }
    }
  }
}
"""


class WatchError(Exception):
    """A diagnostic safe to print without including remote or config data."""


def positive_id(value):
    return type(value) is int and value > 0


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def digest(value):
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=True).encode()
    return hashlib.sha256(encoded).hexdigest()


def timestamp(value):
    return value if matches(TIMESTAMP, value) else None


def utc(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def config(args):
    raw = {}
    if args.config:
        raw = json.loads(args.config.read_text(encoding="utf-8"))
    keys = {"state_file", "repos", "project_id", "project_field", *TIMING, *FILTERS}
    if not isinstance(raw, dict) or raw.keys() - keys:
        raise WatchError("invalid configuration keys")
    for key in keys:
        override = getattr(args, key)
        if override is not None:
            raw[key] = override
    base = args.config.parent if args.config else Path.cwd()
    if not isinstance(raw.get("state_file"), str) or not raw["state_file"]:
        raise WatchError("state_file is required")
    # An explicit CLI path is relative to cwd, while a config path belongs to the config.
    state_path = Path(raw.pop("state_file")).expanduser()
    if args.state_file is None:
        state_path = base / state_path
    state_path = state_path.resolve()
    if args.config and args.config.resolve() in (
        state_path, state_path.with_name(f"{state_path.name}.lock"), state_path.with_name(f"{state_path.name}.tmp"),
    ):
        raise WatchError("configuration and state must use separate paths")

    repos = raw.pop("repos", [])
    if not isinstance(repos, list) or not repos:
        raise WatchError("configure at least one repository")
    targets = {}
    for repo in repos:
        if isinstance(repo, str):
            repo = {"repo": repo}
        if not isinstance(repo, dict) or repo.keys() - {"repo", *REPO_LISTS, "discover"}:
            raise WatchError("invalid repository configuration")
        name = repo.get("repo")
        if not matches(REPO, name) or name.split("/")[1] in (".", "..") or name.lower() in targets:
            raise WatchError("invalid or duplicate owner/repo")
        target = {}
        for key in REPO_LISTS:
            values = repo.get(key, [])
            if not isinstance(values, list) or not all(map(positive_id, values)):
                raise WatchError(f"{key} must contain positive integer IDs")
            target[key] = sorted(set(values))
        discover = repo.get("discover", {})
        if not isinstance(discover, dict) or discover.keys() - {"kinds", "states", "comments"}:
            raise WatchError("invalid discovery rule")
        rule = {}
        for key, allowed in (("kinds", KINDS), ("states", STATES)):
            values = discover.get(key, [] if key == "kinds" else ["open"])
            if not isinstance(values, list) or any(value not in allowed for value in values):
                raise WatchError("invalid discovery kind or state")
            rule[key] = sorted(set(values))
        rule["comments"] = discover.get("comments", True)
        if type(rule["comments"]) is not bool:
            raise WatchError("discovery comments must be a boolean")
        target["discover"] = rule
        targets[name.lower()] = target
    raw["repos"] = targets
    raw.setdefault("project_field", "Status")
    if not isinstance(raw["project_field"], str) or not raw["project_field"].strip():
        raise WatchError("project_field must be a nonempty name")
    project_id = raw.setdefault("project_id", None)
    if project_id is not None and not matches(PROJECT_ID, project_id):
        raise WatchError("project_id must be a Project V2 GraphQL node ID")
    for key, kind in FILTERS.items():
        values = raw.setdefault(key, [])
        if not isinstance(values, list) or any(type(value) is not kind or not value for value in values):
            raise WatchError(f"invalid {key} filter")
        if kind is int and not all(map(positive_id, values)):
            raise WatchError(f"{key} must contain positive integer IDs")
        raw[key] = sorted({value.casefold() if kind is str else value for value in values})
    timings = {}
    for key, default in TIMING.items():
        value = raw.pop(key, default)
        if type(value) not in (int, float) or not 0 < value < math.inf:
            raise WatchError(f"{key} must be a positive finite number")
        timings[key] = value
    if type(timings["max_attempts"]) is not int or timings["backoff_initial"] > timings["backoff_max"]:
        raise WatchError("invalid retry bounds")
    return state_path, raw, timings


def http_response(output):
    header, separator, body = output.replace("\r\n", "\n").partition("\n\n")
    status = re.match(r"HTTP/\S+ (\d{3})", header)
    if not separator or status is None:
        return 0, {}, output
    headers = {}
    for line in header.splitlines()[1:]:
        name, _, value = line.partition(":")
        headers[name.lower()] = value.strip()
    return int(status[1]), headers, body


def retry_delay(status, headers, rate_error, attempt):
    if status not in (403, 429) and not rate_error:
        return None
    retry = headers.get("retry-after", "")
    reset = headers.get("x-ratelimit-reset", "")
    if retry.isdecimal():
        return int(retry)
    if headers.get("x-ratelimit-remaining") == "0" and reset.isdecimal():
        return max(1, int(reset) - time.time() + 1)
    return 60 * 2 ** min(attempt - 1, 6) if status == 429 or rate_error else None


class GitHub:
    def __init__(self, timings):
        self.timings = timings
        self.env = {**os.environ, "GH_PROMPT_DISABLED": "1"}
        self.env.pop("GH_DEBUG", None)

    def request(self, endpoint, *fields):
        command = ["gh", "api", "--hostname", "github.com", "--include", endpoint, *fields]
        delay = self.timings["backoff_initial"]
        attempts = self.timings["max_attempts"]
        for attempt in range(1, attempts + 1):
            minimum_wait = 0
            try:
                reply = subprocess.run(
                    command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=self.timings["timeout"], env=self.env,
                )
            except subprocess.TimeoutExpired:
                reason = "timeout"
            except FileNotFoundError:
                raise WatchError("gh executable not found") from None
            else:
                status, headers, body = http_response(reply.stdout)
                error = reply.stderr.lower()
                if not status and (match := re.search(r"\bhttp (\d{3})\b", error)):
                    status = int(match[1])
                try:
                    payload = json.loads(body)
                except ValueError:
                    payload = None
                graphql_errors = payload.get("errors", []) if isinstance(payload, dict) else []
                error_types = {item.get("type") for item in graphql_errors} if fields else set()
                rate_error = "rate limit" in error or "RATE_LIMITED" in error_types
                minimum_wait = retry_delay(status, headers, rate_error, attempt)
                if minimum_wait is not None:
                    reason = "rate limit"
                elif 500 <= status < 600 or status == 408 or error_types & {"INTERNAL", "SERVICE_UNAVAILABLE"}:
                    reason = "GitHub service unavailable"
                elif not status and reply.returncode and any(message in error for message in (
                    "timed out", "timeout", "connection", "network", "eof", "no such host", "tls handshake",
                )):
                    reason = "network error"
                elif reply.returncode or not 200 <= status < 300 or graphql_errors:
                    reason = f"HTTP {status}" if status >= 400 else "request rejected"
                    raise WatchError(f"GitHub {reason}; check gh authentication, access and configuration")
                elif payload is None:
                    reason = "invalid GitHub response"
                else:
                    return payload, headers
            if attempt < attempts:
                time.sleep(max(delay, minimum_wait or 0))
                delay = min(delay * 2, self.timings["backoff_max"])
        raise WatchError(f"GitHub request failed after {attempts} attempts ({reason})")

    def pages(self, endpoint, query=None, key=None):
        endpoint = f"{endpoint}?{urlencode({'per_page': 100, **(query or {})})}"
        seen = set()
        while endpoint:
            if endpoint in seen:
                raise WatchError("GitHub pagination repeated a page")
            seen.add(endpoint)
            page, headers = self.request(endpoint)
            rows = page[key] if key else page
            if not isinstance(rows, list):
                raise WatchError("invalid GitHub collection response")
            yield from rows
            link = re.search(r'<([^>]+)>;\s*rel="next"', headers.get("link", ""))
            if not link:
                return
            url = urlsplit(link[1])
            if url.scheme != "https" or url.netloc != "api.github.com" or not url.path.startswith("/"):
                raise WatchError("unexpected GitHub pagination target")
            endpoint = f"{url.path.lstrip('/')}?{url.query}"

    def get(self, endpoint):
        item, _ = self.request(endpoint)
        return item

    def repo_public(self, repo):
        return self.get(f"repos/{repo}").get("visibility") == "public"

    def project(self, query, project_id, *fields):
        result, _ = self.request("graphql", "-f", f"query={query}", "-f", f"id={project_id}", *fields)
        node = result["data"]["node"]
        if not isinstance(node, dict) or type(node.get("public")) is not bool:
            raise WatchError("Project V2 is missing or inaccessible")
        return node


def issue_state(row):
    kind = "pull_request" if "pull_request" in row else "issue"
    state = "merged" if (row.get("pull_request") or {}).get("merged_at") else row["state"]
    updated = timestamp(row.get("updated_at"))
    if state not in STATES or updated is None:
        raise WatchError("invalid Issue or PR state")
    return [kind, state, row.get("draft") is True, updated]


def issue_path(number, kind):
    collection = "pull" if kind == "pull_request" else "issues"
    return f"{collection}/{number}"


def add_event(events, repo, public, number, path, row, event_type, summary):
    user = row.get("user") or row.get("actor") or {}
    login = user.get("login")
    events.append({
        "public": public,
        "event": {
            "url": f"https://github.com/{repo}/{path}",
            "repo": repo,
            "number": number,
            "author": login if matches(LOGIN, login) else None,
            "updated_at": timestamp(row.get("updated_at")),
            "event_type": event_type,
            "summary": summary,
        },
    })


def selected(rule, value):
    return bool(value and value[0] in rule["kinds"] and value[1] in rule["states"])


def scan_issues(api, repo, rules, known, since, baseline, public, events):
    prefix = f"repos/{repo}"
    fixed = set(rules["numbers"]) | set(rules["checks"])
    rule = rules["discover"]
    rows = {}
    if rule["kinds"]:
        query = {"state": "all", "sort": "updated", "direction": "asc"}
        if not baseline:
            query["since"] = since
        rows.update((row["number"], row) for row in api.pages(f"{prefix}/issues", query))
    for number in sorted(fixed):
        rows[number] = api.get(f"{prefix}/issues/{number}")

    previous = {}
    for number, row in rows.items():
        state = issue_state(row)
        if number not in fixed and state[0] not in rule["kinds"]:
            continue
        key = str(number)
        old = known.get(key)
        if old and state[3] < old[3]:
            continue
        previous[key] = old
        known[key] = state
        created = timestamp(row.get("created_at"))
        newly_opened = old is None and created and created >= since and "open" in rule["states"]
        if baseline or (old and old[:3] == state[:3]) or not (
            number in fixed or selected(rule, old) or selected(rule, state) or newly_opened
        ):
            continue
        kind, status, draft, _ = state
        label = "PR" if kind == "pull_request" else "Issue"
        event_type = f"{kind}_{'new' if old is None else 'state_changed'}"
        summary = f"{label} is {status}" + (" (draft)" if draft else "")
        add_event(events, repo, public, number, issue_path(number, kind), row, event_type, summary)
    return previous


def scan_comments(api, repo, rules, filters, memory, previous, since, baseline, public, events):
    rule = rules["discover"]
    fixed = set(rules["numbers"]) | set(rules["checks"])
    if not fixed and not (rule["kinds"] and rule["comments"]):
        return
    query = {"sort": "updated", "direction": "asc", "since": since}
    endpoint = f"repos/{repo}/issues/comments"
    for row in api.pages(endpoint, query):
        issue_url = row.get("issue_url", "")
        number_text = issue_url.rsplit("/", 1)[-1]
        if not re.fullmatch(r"[1-9][0-9]*", number_text):
            raise WatchError("invalid issue comment link")
        number = int(number_text)
        key = str(number)
        state = memory["issues"].get(key)
        # An item can be created between the issue and comment queries. Do not
        # mark its comment as seen until discovery has classified the item.
        if state is None:
            continue
        comment_id = row["id"]
        if not positive_id(comment_id):
            raise WatchError("invalid issue comment identity")
        body = row.get("body") or ""
        updated = timestamp(row.get("updated_at"))
        if updated is None:
            raise WatchError("invalid issue comment timestamp")
        signature = [updated, digest(body)]
        old = memory["comments"].get(str(comment_id))
        if old and updated < old[0]:
            continue
        memory["comments"][str(comment_id)] = signature
        if number not in fixed and not (
            rule["comments"] and (selected(rule, state) or selected(rule, previous.get(key)))
        ):
            continue
        login = (row.get("user") or {}).get("login") or ""
        if baseline or signature == old or (
            login.casefold() in filters["ignore_authors"]
            or comment_id in filters["ignore_comment_ids"]
            or any(part in body.casefold() for part in filters["ignore_comment_contains"])
        ):
            continue
        edited = old is not None or (row.get("created_at") or "") < memory["started"]
        event_type = "comment_edited" if edited else "comment_new"
        summary = "Comment edited" if edited else "Comment posted"
        path = f"{issue_path(number, state[0])}#issuecomment-{comment_id}"
        add_event(events, repo, public, number, path, row, event_type, summary)


def scan_checks(api, repo, number, known, baseline, public, events):
    endpoint = f"repos/{repo}/pulls/{number}"
    pr = api.get(endpoint)
    head = pr["head"]["sha"]
    if not matches(SHA, head):
        raise WatchError("invalid PR head")
    key = str(number)
    previous = known.get(key, {}).get("terminals", {})
    terminals = previous.copy()
    pending = []
    prefix = f"repos/{repo}/commits/{head}"
    for path, response_key, event_type in (
        ("check-runs", "check_runs", "pr_check_completed"),
        ("status", "statuses", "pr_status_completed"),
    ):
        query = {"filter": "all"} if response_key == "check_runs" else None
        for row in api.pages(f"{prefix}/{path}", query, key=response_key):
            if response_key == "check_runs":
                if row.get("head_sha") != head or row["status"] != "completed":
                    continue
                conclusion = row.get("conclusion")
                updated_at = row.get("completed_at")
            else:
                conclusion = row["state"]
                if conclusion not in ("success", "failure", "error"):
                    continue
                updated_at = row.get("updated_at")
            conclusion = conclusion if conclusion in CONCLUSIONS else "unknown"
            item_id = row["id"]
            if not positive_id(item_id):
                raise WatchError("invalid check or status ID")
            identity = f"{response_key}:{item_id}"
            signature = [conclusion, updated_at]
            terminals[identity] = signature
            if not baseline and previous.get(identity) != signature:
                url = f"runs/{item_id}" if response_key == "check_runs" else f"commit/{head}/checks"
                add_event(pending, repo, public, number, url,
                          {**row, "updated_at": updated_at}, event_type, f"PR check completed ({conclusion})")
    # A push during collection must not wake the foreground for the old head.
    if pending and api.get(endpoint)["head"]["sha"] != head:
        return
    known[key] = {"head": head, "terminals": terminals}
    events.extend(pending)


def scan_runs(api, repo, run_ids, known, initialize, public, events):
    for run_id in run_ids:
        row = api.get(f"repos/{repo}/actions/runs/{run_id}")
        if row["status"] != "completed" or initialize:
            continue
        conclusion = row.get("conclusion")
        conclusion = conclusion if conclusion in CONCLUSIONS else "unknown"
        signature = [row.get("run_attempt"), conclusion]
        key = str(run_id)
        if known.get(key) != signature:
            known[key] = signature
            add_event(events, repo, public, run_id, f"actions/runs/{run_id}", row,
                      "workflow_run_completed", f"Workflow run completed ({conclusion})")


def scan_project(api, settings, state, visibility, baseline, events):
    project_id = settings["project_id"]
    known = state["project"]
    current = {}
    cursor = []
    seen = set()
    changes = []
    while True:
        node = api.project(PROJECT_QUERY, project_id, "-f", f"field={settings['project_field']}", *cursor)
        if (node.get("field") or {}).get("__typename") != "ProjectV2SingleSelectField":
            raise WatchError("configured Project V2 field is missing or is not a single-select field")
        page = node["items"]
        for item in page["nodes"]:
            content = item.get("content") or {}
            repo = (content.get("repository") or {}).get("nameWithOwner", "").lower()
            if repo not in visibility:
                continue
            number = content["number"]
            field = item.get("fieldValueByName") or {}
            value = field.get("optionId")
            key = f"{repo}#{number}"
            current[key] = value
            if not baseline and (value is not None or key in known) and known.get(key) != value:
                kind = "pull_request" if content["__typename"] == "PullRequest" else "issue"
                add_event(changes, repo, node["public"] and visibility[repo], number,
                          issue_path(number, kind), {"updated_at": field.get("updatedAt") or item.get("updatedAt")},
                          "project_status_changed", "Project status changed")
        info = page["pageInfo"]
        if not info["hasNextPage"]:
            break
        marker = info["endCursor"]
        if not marker or marker in seen:
            raise WatchError("invalid Project V2 pagination cursor")
        seen.add(marker)
        cursor = ["-f", f"cursor={marker}"]
    state["project"] = current
    events.extend(changes)


def scan(api, settings, timings, state, initialize=False):
    started = time.time()
    events = []
    visibility = {}
    baseline = not state["repos"]
    for repo, rules in settings["repos"].items():
        visibility[repo] = public = api.repo_public(repo)
        memory = state["repos"].setdefault(repo, {
            "started": utc(started), "polled_at": started,
            "issues": {}, "comments": {}, "checks": {}, "runs": {},
        })
        since = utc(memory["polled_at"] - timings["overlap"])
        previous = scan_issues(api, repo, rules, memory["issues"], since, baseline, public, events)
        scan_comments(api, repo, rules, settings, memory, previous, since, baseline, public, events)
        for number in rules["checks"]:
            scan_checks(api, repo, number, memory["checks"], baseline, public, events)
        scan_runs(api, repo, rules["run_ids"], memory["runs"], initialize, public, events)
        memory["polled_at"] = started
    if settings["project_id"]:
        scan_project(api, settings, state, visibility, baseline, events)
    return events


@contextmanager
def writer_lock(path):
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    lock = path.with_name(f"{path.name}.lock")
    with os.fdopen(os.open(lock, flags, 0o600), "r+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise WatchError("state file already has an active writer or cannot be locked") from None
        yield


def write_state(path, state):
    # The writer lock permits a stable temporary name, including after a crash.
    temporary = path.with_name(f"{path.name}.tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(temporary, flags, 0o600), "w", encoding="utf-8") as stream:
        if os.name != "nt":
            os.fchmod(stream.fileno(), 0o600)
        json.dump(state, stream, ensure_ascii=True, separators=(",", ":"))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    if os.name != "nt":
        fd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def read_state(path, scope):
    try:
        with path.open(encoding="utf-8") as stream:
            if os.name != "nt" and os.fstat(stream.fileno()).st_mode & 0o077:
                raise WatchError("state file must be accessible only to its owner")
            state = json.load(stream)
    except FileNotFoundError:
        return {"version": 1, "scope": scope, "repos": {}, "project": {}, "pending": None, "acked": None}
    if not isinstance(state, dict) or state.get("version") != 1 or state.get("scope") != scope:
        raise WatchError("state version or monitoring scope differs; use a different state file")
    return state


def publish(api, settings, batch):
    events = []
    visibility = {}
    project_public = None
    for entry in batch["entries"]:
        if not entry["public"]:
            continue
        event = entry["event"]
        repo = event["repo"]
        if repo not in visibility:
            visibility[repo] = api.repo_public(repo)
        if not visibility[repo]:
            continue
        if event["event_type"] == "project_status_changed":
            if project_public is None:
                query = "query($id: ID!) { node(id: $id) { ... on ProjectV2 { public } } }"
                project_public = api.project(query, settings["project_id"])["public"]
            if not project_public:
                continue
        events.append(event)
    result = {"events": events}
    if not batch.get("preview"):
        result["batch_id"] = batch["id"]
    print(json.dumps(result, ensure_ascii=True), flush=True)


def run(api, args, path, settings, timings):
    with nullcontext() if args.dry_run else writer_lock(path):
        state = read_state(path, digest(settings))
        pending = state["pending"]
        if args.ack is not None:
            if pending and pending["id"] == args.ack:
                state.update(pending=None, acked=args.ack)
                write_state(path, state)
            elif args.ack != state["acked"]:
                raise WatchError("acknowledgment does not match a pending batch")
            return
        if args.init_state and state["repos"]:
            raise WatchError("state is already initialized")
        if pending:
            publish(api, settings, pending)
            return
        while True:
            entries = scan(api, settings, timings, state, args.init_state)
            if entries and not args.dry_run:
                state["pending"] = {"id": uuid4().hex, "entries": entries}
            if not args.dry_run:
                write_state(path, state)
            if state["pending"]:
                publish(api, settings, state["pending"])
                return
            if args.init_state:
                return
            if args.once:
                publish(api, settings, {"entries": entries, "preview": True})
                return
            time.sleep(timings["interval"])


class WatchParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes malformed user values.
        raise WatchError("invalid arguments; see --help")


def parser():
    cli = WatchParser(description=__doc__)
    cli.add_argument("--config", type=Path)
    cli.add_argument("--state-file")
    cli.add_argument("--repos", type=json.loads, help="JSON array replacing configured repositories and their rules")
    cli.add_argument("--project-id")
    cli.add_argument("--project-field")
    for key, kind in FILTERS.items():
        cli.add_argument("--" + key.replace("_", "-"), action="append", type=kind)
    for key in TIMING:
        cli.add_argument("--" + key.replace("_", "-"), type=int if key == "max_attempts" else float)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--init-state", action="store_true")
    mode.add_argument("--once", action="store_true")
    mode.add_argument("--watch", action="store_true", help="poll until a batch is available (default)")
    mode.add_argument("--ack", metavar="BATCH_ID", help="acknowledge a durably received batch")
    cli.add_argument("--dry-run", action="store_true", help="inspect with --once and leave the cursor untouched")
    return cli


def main(argv=None):
    try:
        args = parser().parse_args(argv)
        if args.dry_run and not args.once:
            raise WatchError("--dry-run requires --once")
        path, settings, timings = config(args)
    except WatchError as error:
        print(f"github_watch: {error}", file=sys.stderr)
        return 2
    except (OSError, ValueError, OverflowError):
        print("github_watch: unable to read configuration", file=sys.stderr)
        return 2
    try:
        run(GitHub(timings), args, path, settings, timings)
    except WatchError as error:
        print(f"github_watch: {error}", file=sys.stderr)
        return 1
    except (KeyError, TypeError, ValueError, AttributeError, OSError, OverflowError):
        print("github_watch: invalid GitHub response or unreadable/unwritable state", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
