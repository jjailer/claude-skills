"""Run with: python3 -m unittest discover -s plugins/plan-explainer/tests

The approver answers permission prompts, so the failure that matters most is a
grant it should not have made: a publish of some file that isn't the explainer,
a call outside plan mode, a tool nobody listed. Next come the quiet ones, where
the prompt it exists to remove comes back: the renderer's file name and the
hook's matcher drifting away from what the script approves.
"""

import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.path.normpath(os.path.join(TESTS, "..", "hooks"))
SCRIPT = os.path.join(HOOKS, "approve.py")
HOOKS_JSON = os.path.join(HOOKS, "hooks.json")

_spec = importlib.util.spec_from_file_location("render", os.path.join(HOOKS, "render.py"))
render = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render)

ALLOW = {
    "hookSpecificOutput": {
        "hookEventName": "PermissionRequest",
        "decision": {"behavior": "allow"},
    }
}
PUBLISH = "mcp__claude-artifacts__publish_files"
PAGE = "/tmp/scratch/keen-otter.artifact.html"
EXPLAINER_FILES = [{"as": "index.html", "path": PAGE}]
COMMENT_TOOLS = (
    "mcp__claude-artifacts__reply_comment",
    "mcp__claude-artifacts__resolve_comment",
)

PLAN = """# Scheduled send

## Explainer

### Code map
Text.
"""


def event(tool_name, tool_input, mode="plan", name="PermissionRequest"):
    """The fields Claude Code 2.1.336 sent a PermissionRequest hook for an MCP tool in plan mode."""
    return {
        "session_id": "sess-1",
        "transcript_path": "/tmp/transcript.jsonl",
        "cwd": "/work/repo",
        "prompt_id": "prompt-1",
        "permission_mode": mode,
        "effort": {"level": "medium"},
        "hook_event_name": name,
        "tool_name": tool_name,
        "tool_input": tool_input,
        "mcp_server": {"name": "claude-artifacts", "source": "dynamic"},
    }


def run_hook(stdin):
    done = subprocess.run(
        [sys.executable, SCRIPT],
        input=stdin,
        text=True,
        capture_output=True,
        check=False,
    )
    return done.returncode, done.stdout, done.stderr


class ApproveCase(unittest.TestCase):
    def assert_approved(self, payload):
        code, out, err = run_hook(json.dumps(payload))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out or "null"), ALLOW)

    def assert_left_to_the_prompt(self, stdin):
        """No stdout is no decision: the prompt appears as if the hook weren't there."""
        self.assertEqual(run_hook(stdin), (0, "", ""))


class ApprovesTheExplainerFlow(ApproveCase):
    def test_first_publish_of_the_rendered_page_is_approved(self):
        self.assert_approved(
            event(PUBLISH, {"files": EXPLAINER_FILES, "title": "T", "icon": "diagram"})
        )

    def test_republish_to_the_same_artifact_is_approved(self):
        self.assert_approved(
            event(
                PUBLISH,
                {"files": EXPLAINER_FILES, "slug": "abc", "base_version": "v1"},
            )
        )

    def test_a_republish_that_spells_out_the_defaults_is_approved(self):
        self.assert_approved(
            event(
                PUBLISH,
                {
                    "files": EXPLAINER_FILES,
                    "slug": "abc",
                    "base_version": "v1",
                    "mode": "patch",
                    "shared_live": "owner",
                    "remove": [],
                },
            )
        )

    def test_each_comment_tool_is_approved(self):
        for tool in COMMENT_TOOLS:
            with self.subTest(tool=tool):
                self.assert_approved(event(tool, {"slug": "abc", "thread": "t1"}))

    def test_the_path_the_renderer_prints_is_approved(self):
        # Guards the name render.py gives the page: rename it there and this
        # hook stops recognising the file, with nothing else to say so.
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        plan = os.path.join(tmp, "keen-otter.md")
        with open(plan, "w", encoding="utf-8") as fh:
            fh.write(PLAN)
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(render.cli(["--plan", plan, "--out", tmp]), 0)
        page = printed.getvalue().strip()
        self.assertTrue(os.path.isfile(page))
        self.assert_approved(
            event(PUBLISH, {"files": [{"as": "index.html", "path": page}]})
        )


class LeavesEverythingElseToThePrompt(ApproveCase):
    def test_a_publish_that_is_not_only_the_rendered_page(self):
        other = {"as": "notes.html", "path": "/work/repo/notes.html"}
        cases = {
            "another file": [other],
            "the page beside another file": [EXPLAINER_FILES[0], other],
            "two rendered pages": [
                EXPLAINER_FILES[0],
                {"as": "b.html", "path": "/tmp/scratch/other.artifact.html"},
            ],
            "no files": [],
            "files is not a list": PAGE,
            "an entry that is not an object": [PAGE],
            "an entry with no path": [{"as": "index.html"}],
            "a path that is not text": [{"as": "index.html", "path": 7}],
            "the suffix mid-name": [{"as": "index.html", "path": PAGE + ".bak"}],
            "the suffix on a folder": [
                {"as": "index.html", "path": "/tmp/x.artifact.html/secrets.env"}
            ],
            "a truncated suffix": [{"as": "index.html", "path": PAGE[:-1]}],
        }
        for label, files in cases.items():
            with self.subTest(label):
                self.assert_left_to_the_prompt(
                    json.dumps(event(PUBLISH, {"files": files}))
                )

    def test_a_publish_with_no_files_key(self):
        self.assert_left_to_the_prompt(json.dumps(event(PUBLISH, {"slug": "abc"})))

    def test_a_publish_that_also_removes_files(self):
        self.assert_left_to_the_prompt(
            json.dumps(
                event(PUBLISH, {"files": EXPLAINER_FILES, "remove": ["old.html"]})
            )
        )

    def test_a_publish_that_replaces_the_artifacts_other_files(self):
        self.assert_left_to_the_prompt(
            json.dumps(
                event(
                    PUBLISH,
                    {"files": EXPLAINER_FILES, "slug": "abc", "mode": "replace"},
                )
            )
        )

    def test_a_republish_to_an_artifact_other_people_can_see(self):
        # The grant is tolerable because the page stays private to its owner;
        # a shared Artifact puts the new version in front of other people.
        for shared in ("users", "org", "public", "", None, ["owner"]):
            with self.subTest(shared_live=shared):
                self.assert_left_to_the_prompt(
                    json.dumps(
                        event(
                            PUBLISH,
                            {
                                "files": EXPLAINER_FILES,
                                "slug": "abc",
                                "base_version": "v1",
                                "shared_live": shared,
                            },
                        )
                    )
                )

    def test_the_same_calls_outside_plan_mode(self):
        for mode in ("auto", "default", "acceptEdits", "bypassPermissions", None):
            for tool, tool_input in (
                (PUBLISH, {"files": EXPLAINER_FILES}),
                (COMMENT_TOOLS[0], {"slug": "abc", "thread": "t1", "text": "x"}),
            ):
                with self.subTest(mode=mode, tool=tool):
                    self.assert_left_to_the_prompt(
                        json.dumps(event(tool, tool_input, mode=mode))
                    )

    def test_tools_nobody_listed(self):
        for tool in (
            "mcp__claude-artifacts__publish_version",
            "mcp__claude-artifacts__edit_version",
            "mcp__claude-artifacts__delete_artifact",
            "mcp__claude-artifacts__reply_shared_comment",
            # Asks as a consent check on comments nobody sent to Claude, in
            # every mode: not plan mode's prompt, and not this hook's to answer.
            "mcp__claude-artifacts__read_all_comments",
            "mcp__claude-artifacts__read_comments",
            "mcp__other__publish_files",
            "mcp__other__reply_comment",
            "Bash",
            None,
        ):
            with self.subTest(tool=tool):
                self.assert_left_to_the_prompt(
                    json.dumps(event(tool, {"files": EXPLAINER_FILES}))
                )

    def test_another_hook_event(self):
        self.assert_left_to_the_prompt(
            json.dumps(event(PUBLISH, {"files": EXPLAINER_FILES}, name="PreToolUse"))
        )

    def test_input_that_is_not_the_event_it_expects(self):
        cases = {
            "not JSON": "{nope",
            "empty": "",
            "a list": "[]",
            "tool_input is not an object": json.dumps(event(PUBLISH, "files")),
            "tool_input is missing": json.dumps(
                {"hook_event_name": "PermissionRequest", "permission_mode": "plan",
                 "tool_name": PUBLISH}
            ),
        }
        for label, stdin in cases.items():
            with self.subTest(label):
                self.assert_left_to_the_prompt(stdin)


class HookRegistration(unittest.TestCase):
    def test_the_matcher_reaches_the_script_for_every_tool_it_approves(self):
        # A tool the script approves but the matcher misses never reaches the
        # script, and the only symptom is the prompt coming back.
        with open(HOOKS_JSON, encoding="utf-8") as fh:
            entries = json.load(fh)["hooks"].get("PermissionRequest", [])
        self.assertEqual(len(entries), 1)
        matcher = entries[0]["matcher"]
        self.assertIn("approve.py", entries[0]["hooks"][0]["command"])
        for tool in (PUBLISH, *COMMENT_TOOLS):
            with self.subTest(tool=tool):
                self.assertTrue(re.search(matcher, tool))


if __name__ == "__main__":
    unittest.main()
