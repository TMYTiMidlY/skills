"""Exercise the watcher CLI with mocked gh responses and real cursor files."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import github_watch as watch


REPO = "example/widgets"
PRIVATE_REPO = "example/private"
ROOT = f"repos/{REPO}"
HEAD = "a" * 40
OTHER_HEAD = "b" * 40
NOW = 1_800_000_000
SECRET = "ghp_exampleDoNotPrint"


def response(data, status=200, **headers):
    raw = "".join(f"{key.replace('_', '-')}: {value}\n" for key, value in headers.items())
    stdout = f"HTTP/2.0 {status} status\n{raw}\n{json.dumps(data)}"
    return subprocess.CompletedProcess([], int(status >= 400), stdout,
                                       f"HTTP {status}: {SECRET}" if status >= 400 else "")


def issue(number, *, pr=False, state="open", draft=False, merged=False, created=NOW - 500):
    row = {"number": number, "state": state, "created_at": watch.utc(created),
           "updated_at": watch.utc(NOW), "user": {"login": "octocat"}, "title": SECRET}
    if pr:
        row.update(pull_request={"merged_at": watch.utc(NOW) if merged else None}, draft=draft)
    return row


def comment(comment_id, number=1, *, body=SECRET, created=NOW + 1, updated=NOW + 1, author="octocat"):
    return {"id": comment_id, "issue_url": f"https://api.github.com/{ROOT}/issues/{number}",
            "created_at": watch.utc(created), "updated_at": watch.utc(updated),
            "html_url": f"https://example.com/?token={SECRET}", "user": {"login": author}, "body": body}


class GitHubWatchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="github-watch-test-")
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "watch.state"
        self.options = {"state_file": str(self.path), "repos": [{"repo": REPO, "numbers": [1]}]}
        self.now = NOW
        self.calls = []
        self.routes = {ROOT: {"visibility": "public"}, f"{ROOT}/issues/1": issue(1),
                       f"{ROOT}/issues/comments": []}
        self.sleeps = []

    def gh(self, command, **kwargs):
        self.assertEqual(command[:5], ["gh", "api", "--hostname", "github.com", "--include"])
        self.assertEqual(kwargs["timeout"], 25)
        self.assertEqual(kwargs["env"]["GH_PROMPT_DISABLED"], "1")
        self.assertNotIn("GH_DEBUG", kwargs["env"])
        endpoint = command[5]
        self.calls.append(endpoint)
        key = urlsplit(endpoint).path
        data = self.routes[key]
        return data(command) if callable(data) else response(data)

    def cli(self, *opts):
        config = self.path.with_name("config.json")
        config.write_text(json.dumps(self.options), encoding="utf-8")
        stdout, stderr = io.StringIO(), io.StringIO()
        with (patch.object(watch.subprocess, "run", side_effect=self.gh),
              patch.object(watch.time, "time", side_effect=lambda: self.now),
              patch.object(watch.time, "sleep", side_effect=self.sleeps.append),
              patch.dict(os.environ, {"GH_TOKEN": SECRET, "GH_DEBUG": "api"}),
              redirect_stdout(stdout), redirect_stderr(stderr)):
            code = watch.main(["--config", str(config), *opts])
        output = stdout.getvalue()
        self.assertNotIn(SECRET, output + stderr.getvalue())
        return code, json.loads(output) if output else None, stderr.getvalue()

    def ok(self, *opts):
        code, output, diagnostics = self.cli(*opts)
        self.assertEqual((code, diagnostics), (0, ""))
        return output

    def advance(self):
        self.now += 30

    def test_comment_creation_edit_replay_and_ack_after_restart(self):
        self.assertIsNone(self.ok("--init-state"))
        self.advance()
        self.routes[f"{ROOT}/issues/comments"] = [comment(54)]
        first = self.ok("--watch")
        self.assertEqual(first["events"], [{
            "url": f"https://github.com/{REPO}/issues/1#issuecomment-54",
            "repo": REPO, "number": 1, "author": "octocat", "updated_at": watch.utc(NOW + 1),
            "event_type": "comment_new", "summary": "Comment posted",
        }])
        self.assertEqual(self.ok("--once"), first)
        self.assertIsNone(self.ok("--ack", first["batch_id"]))
        self.assertIsNone(self.ok("--ack", first["batch_id"]))
        self.advance()
        # The GitHub timestamp can be unchanged for two edits in the same second.
        self.routes[f"{ROOT}/issues/comments"] = [comment(54, body="second revision")]
        second = self.ok("--once")
        self.assertEqual(second["events"][0]["event_type"], "comment_edited")
        self.assertNotEqual(second["batch_id"], first["batch_id"])
        self.ok("--ack", second["batch_id"])
        self.assertEqual(self.ok("--once"), {"events": []})
        self.assertNotIn(SECRET, self.path.read_text())

    def test_restart_discovers_edit_to_old_comment_and_ignores_stale_page(self):
        self.ok("--init-state")
        self.now += 3600
        created = NOW - 3600
        edited = comment(55, created=created, updated=self.now - 1, body="latest version")
        self.routes[f"{ROOT}/issues/comments"] = [edited]
        batch = self.ok("--once")
        self.assertEqual(batch["events"][0]["event_type"], "comment_edited")
        self.ok("--ack", batch["batch_id"])
        self.routes[f"{ROOT}/issues/comments"] = [comment(55, created=created, updated=NOW + 2)]
        self.assertEqual(self.ok("--once"), {"events": []})

    def test_discovery_adds_new_items_and_state_changes_with_filters_and_pagination(self):
        self.options["repos"][0]["discover"] = {
            "kinds": ["issue", "pull_request"], "states": ["open"], "comments": True,
        }
        self.options["ignore_authors"] = ["AutoBot[bot]"]
        self.options["ignore_comment_ids"] = [24]
        self.options["ignore_comment_contains"] = ["automated receipt"]
        self.routes[f"{ROOT}/issues"] = [issue(1), issue(6, pr=True, draft=True),
                                         issue(9, state="closed")]
        self.ok("--init-state")
        self.advance()
        self.routes[f"{ROOT}/issues"] = [
            issue(4, created=NOW + 4), issue(6, pr=True, state="closed", merged=True),
            issue(9, state="closed"),
        ]

        def comments_page(command):
            if "page=2" in command[5]:
                return response([comment(25, 4)])
            return response([
                comment(21, 9), comment(22, 4, author="autobot[bot]"),
                comment(23, 4, body="An AUTOMATED receipt."), comment(24, 4),
            ], link=f'<https://api.github.com/{ROOT}/issues/comments?page=2>; rel="next"')

        self.routes[f"{ROOT}/issues/comments"] = comments_page
        batch = self.ok("--once")
        self.assertEqual([(item["event_type"], item["number"]) for item in batch["events"]],
                         [("issue_new", 4), ("pull_request_state_changed", 6), ("comment_new", 4)])
        self.assertEqual(batch["events"][1]["summary"], "PR is merged")
        self.assertTrue(any("since=" in call for call in self.calls if "/issues?" in call))

    def test_pr_checks_follow_current_head_and_legacy_commit_status(self):
        self.options["repos"][0]["checks"] = [7]
        self.routes[f"{ROOT}/issues/7"] = issue(7, pr=True)
        self.routes[f"{ROOT}/pulls/7"] = {"head": {"sha": HEAD}}
        checks = f"{ROOT}/commits/{HEAD}/check-runs"
        statuses = f"{ROOT}/commits/{HEAD}/status"
        terminal = {"id": 19, "head_sha": HEAD, "status": "completed",
                    "conclusion": "success", "completed_at": watch.utc(NOW + 1)}
        self.routes[checks] = {"check_runs": [{**terminal, "status": "in_progress"}]}
        self.routes[statuses] = {"statuses": []}
        self.ok("--init-state")
        self.advance()
        self.routes[checks] = {"check_runs": [terminal, {**terminal, "id": 20, "head_sha": OTHER_HEAD}]}
        self.routes[statuses] = {"statuses": [{"id": 3, "state": "failure", "updated_at": watch.utc(NOW + 2)}]}
        batch = self.ok("--once")
        self.assertEqual([(item["event_type"], item["url"]) for item in batch["events"]], [
            ("pr_check_completed", f"https://github.com/{REPO}/runs/19"),
            ("pr_status_completed", f"https://github.com/{REPO}/commit/{HEAD}/checks"),
        ])
        self.ok("--ack", batch["batch_id"])
        self.assertEqual(self.ok("--once"), {"events": []})
        self.routes[f"{ROOT}/pulls/7"]["head"]["sha"] = OTHER_HEAD
        self.routes[f"{ROOT}/commits/{OTHER_HEAD}/check-runs"] = {"check_runs": []}
        self.routes[f"{ROOT}/commits/{OTHER_HEAD}/status"] = {"statuses": []}
        self.assertEqual(self.ok("--once"), {"events": []})
        self.routes[f"{ROOT}/pulls/7"]["head"]["sha"] = HEAD
        self.assertEqual(self.ok("--once"), {"events": []})

    def test_head_moving_during_check_scan_discards_stale_completion(self):
        self.options["repos"][0]["checks"] = [7]
        self.routes[f"{ROOT}/issues/7"] = issue(7, pr=True)
        self.routes[f"{ROOT}/pulls/7"] = {"head": {"sha": HEAD}}
        checks = f"{ROOT}/commits/{HEAD}/check-runs"
        self.routes[checks] = {"check_runs": []}
        self.routes[f"{ROOT}/commits/{HEAD}/status"] = {"statuses": []}
        self.ok("--init-state")
        self.advance()
        heads = iter((HEAD, OTHER_HEAD))
        self.routes[f"{ROOT}/pulls/7"] = lambda _: response({"head": {"sha": next(heads)}})
        self.routes[checks] = {"check_runs": [{"id": 19, "head_sha": HEAD, "status": "completed",
                                             "conclusion": "success"}]}
        self.assertEqual(self.ok("--once"), {"events": []})

    def test_workflow_run_terminal_on_first_sample_and_after_rerun(self):
        self.options["repos"][0]["run_ids"] = [310]
        endpoint = f"{ROOT}/actions/runs/310"
        self.routes[endpoint] = {"status": "completed", "conclusion": "failure", "run_attempt": 1}
        self.ok("--init-state")
        first = self.ok("--watch")
        event = first["events"][0]
        self.assertEqual((event["event_type"], event["number"], event["summary"]),
                         ("workflow_run_completed", 310, "Workflow run completed (failure)"))
        self.ok("--ack", first["batch_id"])
        self.routes[endpoint]["updated_at"] = watch.utc(NOW + 5)
        self.assertEqual(self.ok("--once"), {"events": []})
        self.routes[endpoint].update(status="in_progress", run_attempt=2)
        self.assertEqual(self.ok("--once"), {"events": []})
        self.routes[endpoint].update(status="completed", conclusion="success")
        self.assertEqual(self.ok("--once")["events"][0]["summary"], "Workflow run completed (success)")

    def test_watch_sleeps_without_output_and_recovers_one_timeout(self):
        self.ok("--init-state")
        self.advance()
        answers = iter(["timeout", [], [comment(59)]])

        def next_comment(command):
            value = next(answers)
            if value == "timeout":
                raise subprocess.TimeoutExpired(command, 25, output=SECRET)
            return response(value)

        self.routes[f"{ROOT}/issues/comments"] = next_comment
        self.assertEqual(self.ok("--watch")["events"][0]["event_type"], "comment_new")
        self.assertEqual(self.sleeps, [1, 30])

    def test_rate_limit_and_partial_page_failure_preserve_cursor(self):
        self.ok("--init-state")
        self.advance()
        before = self.path.read_bytes()
        self.routes[f"{ROOT}/issues/comments"] = lambda cmd: (
            response({}, 429, retry_after="7") if "page=2" in cmd[5] else
            response([comment(60)], link=f'<https://api.github.com/{ROOT}/issues/comments?page=2>; rel="next"')
        )
        code, output, diagnostics = self.cli("--once")
        self.assertEqual((code, output), (1, None))
        self.assertIn("4 attempts (rate limit)", diagnostics)
        self.assertEqual(self.sleeps, [7, 7, 7])
        self.assertEqual(self.path.read_bytes(), before)
        self.routes[f"{ROOT}/issues/comments"] = [comment(60)]
        self.assertEqual(len(self.ok("--once")["events"]), 1)

    def test_atomic_save_and_read_only_preview(self):
        self.ok("--init-state")
        self.advance()
        before = self.path.read_bytes()
        self.routes[f"{ROOT}/issues/comments"] = [comment(61)]
        self.assertEqual(len(self.ok("--once", "--dry-run")["events"]), 1)
        self.assertEqual(self.path.read_bytes(), before)
        with patch.object(watch.os, "replace", side_effect=OSError(SECRET)):
            self.assertEqual(self.cli("--once")[:2], (1, None))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(len(self.ok("--once")["events"]), 1)
        self.assertFalse(self.path.with_suffix(".state.tmp").exists())
        if os.name != "nt":
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_output_failure_after_state_write_can_be_replayed(self):
        self.ok("--init-state")
        self.advance()
        self.routes[f"{ROOT}/issues/comments"] = [comment(64)]
        with patch.object(watch, "publish", side_effect=BrokenPipeError(SECRET)):
            self.assertEqual(self.cli("--watch")[:2], (1, None))
        saved = json.loads(self.path.read_text())["pending"]
        recovered = self.ok("--watch")
        self.assertEqual(recovered["batch_id"], saved["id"])
        self.assertEqual(len(recovered["events"]), 1)
        self.ok("--ack", recovered["batch_id"])
        self.assertEqual(self.ok("--once"), {"events": []})

    def test_private_events_wake_with_empty_public_output_and_publicity_is_rechecked(self):
        self.ok("--init-state")
        self.advance()
        self.routes[f"{ROOT}/issues/comments"] = [comment(62)]
        public = self.ok("--once")
        self.routes[ROOT] = {"visibility": "private"}
        self.assertEqual(self.ok("--watch"), {"events": [], "batch_id": public["batch_id"]})
        self.ok("--ack", public["batch_id"])
        self.routes[f"{ROOT}/issues/comments"] = [comment(62), comment(63)]
        self.assertEqual(self.ok("--watch")["events"], [])
        self.assertEqual(json.loads(self.path.read_text())["pending"]["entries"][0]["event"]["number"], 1)

    def test_project_pages_and_private_panel_output(self):
        self.options.update(project_id="PVT_example")
        self.options["repos"].append(PRIVATE_REPO)
        self.routes[f"repos/{PRIVATE_REPO}"] = {"visibility": "private"}
        selection = {"optionId": "pending", "updatedAt": watch.utc(NOW)}
        content = {"__typename": "PullRequest", "repository": {"nameWithOwner": REPO},
                   "number": 17, "updatedAt": watch.utc(NOW)}

        def project_page(command):
            second = "cursor=next" in command
            self.assertIn("field=Status", command)
            return response({"data": {"node": {
                "public": False, "field": {"__typename": "ProjectV2SingleSelectField"},
                "items": {"nodes": [{"content": content, "fieldValueByName": selection}] if second else [],
                          "pageInfo": {"hasNextPage": not second, "endCursor": "next"}},
            }}})

        self.routes["graphql"] = project_page
        self.ok("--init-state")
        selection["optionId"] = "done"
        batch = self.ok("--watch")
        self.assertEqual(batch["events"], [])
        entry = json.loads(self.path.read_text())["pending"]["entries"][0]
        self.assertEqual(entry["event"]["event_type"], "project_status_changed")
        self.assertEqual(entry["event"]["url"], f"https://github.com/{REPO}/pull/17")

    def test_state_lock_and_cli_scope_override(self):
        self.ok("--init-state")
        with watch.writer_lock(self.path):
            self.assertIn("active writer", self.cli("--once")[2])
        self.assertIn("scope differs", self.cli("--once", "--repos", json.dumps([REPO]))[2])
        self.assertEqual(self.ok("--once", "--interval", "90", "--max-attempts", "2"), {"events": []})


if __name__ == "__main__":
    unittest.main()
