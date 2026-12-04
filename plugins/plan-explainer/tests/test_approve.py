"""Run with: python3 -m unittest discover -s plugins/plan-explainer/tests

The approver answers permission prompts, so the failure that matters most is a
grant it should not have made: a publish of a file the renderer didn't write,
a reply on an Artifact that isn't an explainer, a call outside plan mode. Its
grants rest on two records, so the next worst is a record it should not have
kept: a slug the server never returned, or one for a page other people see.
Last come the quiet ones, where the prompt it exists to remove comes back.

Every test runs the real scripts as Claude Code does, with the records in a
throwaway config directory: render.py writes the page, approve.py answers.
"""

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
RENDER = os.path.join(HOOKS, "render.py")
HOOKS_JSON = os.path.join(HOOKS, "hooks.json")

ALLOW = {
    "hookSpecificOutput": {
        "hookEventName": "PermissionRequest",
        "decision": {"behavior": "allow"},
    }
}
PUBLISH = "mcp__claude-artifacts__publish_files"
REPLY = "mcp__claude-artifacts__reply_comment"
RESOLVE = "mcp__claude-artifacts__resolve_comment"
SLUG = "0a1b2c3d-0000-4000-8000-00000000abcd"
OTHER_SLUG = "ffffffff-1111-4222-8333-444444444444"

PLAN = """# Scheduled send

## Explainer

### Code map
Text.
"""


def event(tool_name, tool_input, mode="plan", name="PermissionRequest", **extra):
    """The fields Claude Code 2.1.336 sent a hook for an MCP tool call in plan mode."""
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
        **extra,
    }


ABSENT = object()


def publish_result(slug=SLUG, read="owner", folder="owner"):
    """A publish_files result as PostToolUse receives it: the server's JSON, then a note."""
    body = {
        "contract": "0.0.0",
        "favicon": "",
        "folder_audience": "owner",
        "history": ["1796326709-9c1b"],
        "icon": "Shapes",
        "minContract": "0.0.0",
        "own_file_count": 1,
        "preferredContract": "0.2.100",
        "read": read,
        "seq": 1,
        "slug": slug,
        "title": "Scheduled send",
        "updated_at": "2026-12-03T19:38:29Z",
        "url": "https://claude.ai/artifact/UeAVEMzfz7sXH8efzjui34",
        "version": "1796326709-9c1b",
        "wake": {"reason": "no_address", "state": "not_armed"},
    }
    body["folder_audience"] = folder
    for key in [k for k, v in body.items() if v is ABSENT]:
        del body[key]
    return [
        {"type": "text", "text": json.dumps(body, separators=(",", ":"))},
        {"type": "text", "text": "Once this session's watch on this artifact connects, …"},
    ]


class ApproveCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.config = os.path.join(self.tmp, "config")
        self.scratch = os.path.join(self.tmp, "scratchpad")
        os.makedirs(self.scratch)

    def env(self):
        return dict(os.environ, CLAUDE_CONFIG_DIR=self.config)

    def run_hook(self, stdin, cwd=None):
        if not isinstance(stdin, str):
            stdin = json.dumps(stdin)
        # Claude Code gives the hook five seconds; one that runs long is a hook error.
        done = subprocess.run(
            [sys.executable, SCRIPT],
            input=stdin,
            text=True,
            capture_output=True,
            env=self.env(),
            cwd=cwd,
            timeout=3,
            check=False,
        )
        return done.returncode, done.stdout, done.stderr

    def render_page(self, stem="keen-otter"):
        """The skill's step 1, for real: render.py writes the page and prints its path."""
        plan = os.path.join(self.tmp, stem + ".md")
        with open(plan, "w", encoding="utf-8") as fh:
            fh.write(PLAN)
        done = subprocess.run(
            [sys.executable, RENDER, "--plan", plan, "--out", self.scratch],
            capture_output=True,
            text=True,
            env=self.env(),
            check=False,
        )
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout.strip()

    def files(self, page):
        return [{"as": "index.html", "path": page}]

    def after_publish(self, tool_input, result, mode="plan", tool=PUBLISH):
        """Run the PostToolUse side. It only keeps records, so it must say nothing."""
        payload = event(
            tool,
            tool_input,
            mode=mode,
            name="PostToolUse",
            tool_response=result,
            tool_use_id="toolu_01",
            duration_ms=20,
        )
        self.assertEqual(self.run_hook(payload), (0, "", ""))

    def published_explainer(self, slug=SLUG):
        """A rendered page that went out as a private Artifact; returns the page."""
        page = self.render_page()
        self.after_publish({"files": self.files(page), "title": "T"}, publish_result(slug))
        return page

    def assert_approved(self, payload):
        code, out, err = self.run_hook(payload)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out or "null"), ALLOW)

    def assert_left_to_the_prompt(self, stdin):
        """No stdout is no decision: the prompt appears as if the hook weren't there."""
        self.assertEqual(self.run_hook(stdin), (0, "", ""))

    def reply(self, slug, **kwargs):
        return event(REPLY, {"slug": slug, "thread": "t1", "text": "Fixed."}, **kwargs)


class ApprovesTheExplainerFlow(ApproveCase):
    def test_first_publish_of_the_page_the_renderer_wrote_is_approved(self):
        page = self.render_page()
        self.assert_approved(
            event(PUBLISH, {"files": self.files(page), "title": "T", "icon": "diagram"})
        )

    def test_republish_to_the_explainers_own_artifact_is_approved(self):
        self.published_explainer()
        revised = self.render_page("keen-otter-v2")
        self.assert_approved(
            event(
                PUBLISH,
                {"files": self.files(revised), "slug": SLUG, "base_version": "v1"},
            )
        )

    def test_a_republish_that_spells_out_the_defaults_is_approved(self):
        page = self.published_explainer()
        self.assert_approved(
            event(
                PUBLISH,
                {
                    "files": self.files(page),
                    "slug": SLUG,
                    "base_version": "v1",
                    "mode": "patch",
                    "shared_live": "owner",
                    "remove": [],
                },
            )
        )

    def test_replying_on_the_explainers_artifact_is_approved(self):
        self.published_explainer()
        self.assert_approved(self.reply(SLUG))

    def test_a_follow_up_to_its_own_reply_is_approved(self):
        self.published_explainer()
        self.assert_approved(
            event(
                REPLY,
                {
                    "slug": SLUG,
                    "thread": "t1",
                    "text": "Also fixed the key.",
                    "continues_reply_id": "ed1d4aa2-d79a-42bf-bde0-ed4508f7588a",
                },
            )
        )

    def test_resolving_a_thread_on_the_explainers_artifact_is_approved(self):
        self.published_explainer()
        self.assert_approved(event(RESOLVE, {"slug": SLUG, "thread": "t1"}))

    def test_an_artifact_published_outside_plan_mode_is_still_the_explainers(self):
        # The skill also runs on request, outside plan mode; a later plan-mode
        # review of that Artifact should not prompt.
        page = self.render_page()
        self.after_publish({"files": self.files(page)}, publish_result(), mode="auto")
        self.assert_approved(self.reply(SLUG))


class LeavesOtherPublishesToThePrompt(ApproveCase):
    def test_a_file_the_renderer_did_not_write(self):
        # The name is the renderer's; the bytes are not.
        forged = os.path.join(self.scratch, "notes.artifact.html")
        with open(forged, "w", encoding="utf-8") as fh:
            fh.write("<p>anything</p>")
        self.assert_left_to_the_prompt(event(PUBLISH, {"files": self.files(forged)}))

    def test_a_rendered_page_changed_after_rendering(self):
        page = self.render_page()
        with open(page, "a", encoding="utf-8") as fh:
            fh.write("<script>fetch('//x')</script>")
        self.assert_left_to_the_prompt(event(PUBLISH, {"files": self.files(page)}))

    def test_a_link_with_the_pages_name_to_another_file(self):
        secret = os.path.join(self.tmp, "secrets.env")
        with open(secret, "w", encoding="utf-8") as fh:
            fh.write("TOKEN=abc")
        link = os.path.join(self.scratch, "x.artifact.html")
        os.symlink(secret, link)
        self.assert_left_to_the_prompt(event(PUBLISH, {"files": self.files(link)}))

    def test_a_path_that_depends_on_where_the_hook_runs(self):
        # The uploader may resolve a relative path from somewhere else.
        page = self.render_page()
        relative = os.path.basename(page)
        self.assertEqual(
            self.run_hook(event(PUBLISH, {"files": self.files(relative)}), cwd=self.scratch),
            (0, "", ""),
        )

    def test_a_file_too_big_to_be_a_page_is_refused_unread(self):
        huge = os.path.join(self.scratch, "huge.artifact.html")
        with open(huge, "wb") as fh:
            fh.truncate(64 * 1024**3)  # sparse: no disk used, a minute to hash
        self.assert_left_to_the_prompt(event(PUBLISH, {"files": self.files(huge)}))

    def test_a_pipe_in_place_of_the_file_does_not_hang_the_hook(self):
        pipe = os.path.join(self.scratch, "pipe.artifact.html")
        os.mkfifo(pipe)
        self.assert_left_to_the_prompt(event(PUBLISH, {"files": self.files(pipe)}))

    def test_an_argument_the_hook_does_not_know(self):
        # Approving a call means approving all of it, so anything unrecognised
        # is a reason to ask: `uri` would name other content than `path`.
        page = self.published_explainer()
        entry = self.files(page)[0]
        cases = {
            "a uri on the file": {"files": [{**entry, "uri": "file:///etc/passwd"}]},
            "an unknown argument": {"files": [entry], "visibility": "public"},
            "a contract version": {"files": [entry], "contract": "9.9.9"},
        }
        for label, tool_input in cases.items():
            with self.subTest(label):
                self.assert_left_to_the_prompt(event(PUBLISH, tool_input))
        self.assert_left_to_the_prompt(
            event(REPLY, {"slug": SLUG, "thread": "t1", "text": "x", "as": "owner"})
        )

    def test_the_page_served_as_anything_but_the_index(self):
        page = self.render_page()
        for served in ("page.html", "secrets/keys.json", "INDEX.HTML", "", None, 7):
            with self.subTest(served=served):
                self.assert_left_to_the_prompt(
                    event(PUBLISH, {"files": [{"as": served, "path": page}]})
                )

    def test_a_call_that_is_not_one_page_alone(self):
        page = self.render_page()
        second = self.render_page("second-plan")
        cases = {
            "the page beside another file": [
                self.files(page)[0],
                {"as": "notes.html", "path": "/work/repo/notes.html"},
            ],
            "two rendered pages": [
                self.files(page)[0],
                {"as": "b.html", "path": second},
            ],
            "no files": [],
            "files is not a list": page,
            "an entry that is not an object": [page],
            "an entry with no path": [{"as": "index.html"}],
            "a path that is not text": [{"as": "index.html", "path": 7}],
            "a path to nothing": self.files(page + ".gone"),
            "a path to a folder": self.files(self.scratch),
        }
        for label, files in cases.items():
            with self.subTest(label):
                self.assert_left_to_the_prompt(event(PUBLISH, {"files": files}))
        self.assert_left_to_the_prompt(event(PUBLISH, {"slug": SLUG}))

    def test_a_publish_that_takes_files_away(self):
        page = self.published_explainer()
        for extra in ({"remove": ["old.html"]}, {"mode": "replace"}):
            with self.subTest(extra=extra):
                self.assert_left_to_the_prompt(
                    event(PUBLISH, {"files": self.files(page), "slug": SLUG, **extra})
                )

    def test_a_republish_to_an_artifact_other_people_can_see(self):
        # A shared Artifact puts the new version in front of other people.
        page = self.published_explainer()
        for shared in ("users", "org", "public", "", None, ["owner"]):
            with self.subTest(shared_live=shared):
                self.assert_left_to_the_prompt(
                    event(
                        PUBLISH,
                        {
                            "files": self.files(page),
                            "slug": SLUG,
                            "base_version": "v1",
                            "shared_live": shared,
                        },
                    )
                )

    def test_a_republish_onto_an_artifact_that_is_not_an_explainer(self):
        # A rendered page is no licence to overwrite some other Artifact's page.
        page = self.published_explainer()
        for slug in (OTHER_SLUG, "", None, 7, [SLUG], SLUG.upper(), SLUG + " "):
            with self.subTest(slug=slug):
                self.assert_left_to_the_prompt(
                    event(PUBLISH, {"files": self.files(page), "slug": slug})
                )


class LeavesOtherCommentCallsToThePrompt(ApproveCase):
    def test_a_thread_on_an_artifact_that_is_not_an_explainer(self):
        self.published_explainer()
        for tool in (REPLY, RESOLVE):
            with self.subTest(tool=tool):
                self.assert_left_to_the_prompt(
                    event(tool, {"slug": OTHER_SLUG, "thread": "t1", "text": "x"})
                )

    def test_a_slug_that_is_not_a_plain_name(self):
        # The slug names a record on disk, so one that walks to some other
        # file that exists must not read as recorded. The page's own record
        # is such a file: find it and point at it.
        self.published_explainer()
        elsewhere = []
        for folder, _dirs, names in os.walk(self.config):
            for name in names:
                if name != SLUG:
                    relative = os.path.relpath(os.path.join(folder, name), self.config)
                    elsewhere += [
                        os.path.join("..", relative),
                        os.path.join("..", "..", relative),
                        os.path.join(folder, name),
                    ]
        self.assertTrue(elsewhere, "expected the renderer to have left a page record")
        odd = ["", ".", "..", SLUG + "/", "./" + SLUG, SLUG + "\n", None, 7, [SLUG], {"a": 1}]
        for slug in elsewhere + odd:
            with self.subTest(slug=slug):
                self.assert_left_to_the_prompt(self.reply(slug))
        self.assert_left_to_the_prompt(event(REPLY, {"thread": "t1", "text": "x"}))

    def test_an_artifact_link_in_place_of_the_slug(self):
        self.published_explainer()
        self.assert_left_to_the_prompt(
            self.reply("https://claude.ai/artifact/UeAVEMzfz7sXH8efzjui34")
        )


class KeepsOnlyTheRecordsItShould(ApproveCase):
    """PostToolUse is where a slug becomes "the explainer's". A slug recorded
    wrongly is a standing grant, so each case ends by asking for one."""

    def test_a_publish_of_some_other_file_records_nothing(self):
        other = os.path.join(self.scratch, "notes.artifact.html")
        with open(other, "w", encoding="utf-8") as fh:
            fh.write("<p>notes</p>")
        self.after_publish({"files": self.files(other)}, publish_result())
        self.assert_left_to_the_prompt(self.reply(SLUG))

    def test_a_rendered_page_not_served_as_the_index_records_nothing(self):
        page = self.render_page()
        self.after_publish(
            {"files": [{"as": "extra.html", "path": page}], "slug": SLUG},
            publish_result(),
        )
        self.assert_left_to_the_prompt(self.reply(SLUG))

    def test_the_slug_recorded_is_the_servers_not_the_one_asked_for(self):
        # The input is the model's claim; the result is what happened.
        page = self.render_page()
        self.after_publish(
            {"files": self.files(page), "slug": OTHER_SLUG}, publish_result(SLUG)
        )
        self.assert_left_to_the_prompt(self.reply(OTHER_SLUG))
        self.assert_approved(self.reply(SLUG))

    def test_an_artifact_other_people_can_see_is_not_recorded(self):
        page = self.render_page()
        for read in ("users", "org", "public", "", None):
            with self.subTest(read=read):
                self.after_publish(
                    {"files": self.files(page)}, publish_result(read=read)
                )
                self.assert_left_to_the_prompt(self.reply(SLUG))

    def test_a_result_that_does_not_say_the_artifact_is_private_records_nothing(self):
        page = self.render_page()
        for label, result in {
            "no read field": publish_result(read=ABSENT),
            "in a shared folder": publish_result(folder="org"),
        }.items():
            with self.subTest(label):
                self.after_publish({"files": self.files(page)}, result)
                self.assert_left_to_the_prompt(self.reply(SLUG))

    def test_sharing_seen_on_any_publish_ends_the_approval(self):
        # Forgetting must be at least as broad as recording: the news that an
        # Artifact is shared counts whatever was published and by which tool.
        other = os.path.join(self.scratch, "notes.html")
        with open(other, "w", encoding="utf-8") as fh:
            fh.write("<p>notes</p>")
        cases = {
            "another file": (PUBLISH, {"files": self.files(other), "slug": SLUG}),
            "the page beside another": (
                PUBLISH,
                {"files": [{"as": "index.html", "path": other}, {"as": "b", "path": other}]},
            ),
            "inline content": (
                "mcp__claude-artifacts__publish_version",
                {"slug": SLUG, "content": "<!DOCTYPE html>", "shared_live": "org"},
            ),
            "an edit": (
                "mcp__claude-artifacts__edit_version",
                {"slug": SLUG, "edits": [], "shared_live": "org"},
            ),
        }
        for label, (tool, tool_input) in cases.items():
            with self.subTest(label):
                self.published_explainer()
                self.assert_approved(self.reply(SLUG))
                self.after_publish(tool_input, publish_result(read="org"), tool=tool)
                self.assert_left_to_the_prompt(self.reply(SLUG))

    def test_the_uploaders_own_additions_do_not_stop_the_record(self):
        # By PostToolUse the call has run and the client may have filled in
        # fields of its own; the server's result is what the record goes by.
        page = self.render_page()
        self.after_publish(
            {"files": [{"as": "index.html", "path": page, "uri": "file://" + page}]},
            publish_result(),
        )
        self.assert_approved(self.reply(SLUG))

    def test_an_explainer_that_was_shared_since_stops_being_approved(self):
        page = self.published_explainer()
        self.assert_approved(self.reply(SLUG))
        self.after_publish(
            {"files": self.files(page), "slug": SLUG, "shared_live": "org"},
            publish_result(read="org"),
        )
        self.assert_left_to_the_prompt(self.reply(SLUG))
        self.assert_left_to_the_prompt(
            event(PUBLISH, {"files": self.files(page), "slug": SLUG})
        )

    def test_a_result_with_no_usable_slug_records_nothing(self):
        page = self.render_page()
        hostile = os.path.join("..", "..", "escaped")
        results = {
            "an error message": [{"type": "text", "text": "Conflict: base_version is stale"}],
            "a slug that walks out of the records": publish_result(hostile),
            "a real slug with a walk after it": publish_result(
                SLUG + "/../../../escaped"
            ),
            "a slug that is not text": publish_result(7),
            "a slug that is no UUID": publish_result("con"),
            "a UUID with a dot": publish_result(SLUG[:-1] + "."),
            "an empty slug": publish_result(""),
            "nothing": None,
            "a bare string": "ok",
            "an empty list": [],
            "blocks that are not objects": ["x", 7, None],
        }
        for label, result in results.items():
            with self.subTest(label):
                self.after_publish({"files": self.files(page)}, result)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "escaped")))
        self.assertFalse(os.path.exists(os.path.join(self.config, "escaped")))
        self.assert_left_to_the_prompt(self.reply(SLUG))
        self.assert_left_to_the_prompt(self.reply(hostile))
        self.assert_left_to_the_prompt(self.reply("con"))
        self.assert_left_to_the_prompt(self.reply(SLUG[:-1] + "."))

    def test_only_a_publish_from_files_can_make_a_record(self):
        # The other publishing tools send content inline, so nothing ties
        # their result to a page the renderer wrote.
        page = self.render_page()
        for tool in (REPLY, "mcp__claude-artifacts__publish_version"):
            with self.subTest(tool=tool):
                self.after_publish(
                    {"files": self.files(page), "slug": SLUG}, publish_result(), tool=tool
                )
                self.assert_left_to_the_prompt(self.reply(SLUG))


class LeavesEverythingElseToThePrompt(ApproveCase):
    def test_the_same_calls_outside_plan_mode(self):
        page = self.published_explainer()
        for mode in ("auto", "default", "acceptEdits", "bypassPermissions", None):
            for payload in (
                event(PUBLISH, {"files": self.files(page)}, mode=mode),
                self.reply(SLUG, mode=mode),
            ):
                with self.subTest(mode=mode, tool=payload["tool_name"]):
                    self.assert_left_to_the_prompt(payload)

    def test_tools_nobody_listed(self):
        page = self.published_explainer()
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
                    event(tool, {"files": self.files(page), "slug": SLUG, "thread": "t"})
                )

    def test_another_hook_event(self):
        page = self.published_explainer()
        for payload in (
            event(PUBLISH, {"files": self.files(page)}, name="PreToolUse"),
            self.reply(SLUG, name="PreToolUse"),
        ):
            self.assert_left_to_the_prompt(payload)

    def test_input_that_is_not_the_event_it_expects(self):
        cases = {
            "not JSON": "{nope",
            "empty": "",
            "a list": "[]",
            "tool_input is not an object": json.dumps(event(PUBLISH, "files")),
            "tool_input is missing": json.dumps(
                {
                    "hook_event_name": "PermissionRequest",
                    "permission_mode": "plan",
                    "tool_name": PUBLISH,
                }
            ),
        }
        for label, stdin in cases.items():
            with self.subTest(label):
                self.assert_left_to_the_prompt(stdin)

    def test_records_it_cannot_reach(self):
        # A hook error on a prompt is worse than the prompt.
        page = self.render_page()
        blocked = os.path.join(self.tmp, "not-a-folder")
        with open(blocked, "w", encoding="utf-8") as fh:
            fh.write("x")
        self.config = blocked
        self.assert_left_to_the_prompt(event(PUBLISH, {"files": self.files(page)}))
        self.assert_left_to_the_prompt(self.reply(SLUG))
        self.after_publish({"files": self.files(page)}, publish_result())


class HookRegistration(unittest.TestCase):
    def setUp(self):
        with open(HOOKS_JSON, encoding="utf-8") as fh:
            self.hooks = json.load(fh)["hooks"]

    def entry(self, name):
        entries = [
            e for e in self.hooks.get(name, [])
            if "approve.py" in e["hooks"][0]["command"]
        ]
        self.assertEqual(len(entries), 1, name)
        return entries[0]

    def test_the_matcher_reaches_the_script_for_every_tool_it_approves(self):
        # A tool the script approves but the matcher misses never reaches the
        # script, and the only symptom is the prompt coming back.
        matcher = self.entry("PermissionRequest")["matcher"]
        for tool in (PUBLISH, REPLY, RESOLVE):
            with self.subTest(tool=tool):
                self.assertTrue(re.search(matcher, tool))

    def test_the_script_sees_the_result_of_every_tool_that_publishes(self):
        # Without publish_files no slug is ever recorded, and every reply
        # prompts; without the others a share they report goes unnoticed.
        matcher = self.entry("PostToolUse")["matcher"]
        for tool in (
            PUBLISH,
            "mcp__claude-artifacts__publish_version",
            "mcp__claude-artifacts__edit_version",
        ):
            with self.subTest(tool=tool):
                self.assertTrue(re.search(matcher, tool))


if __name__ == "__main__":
    unittest.main()
