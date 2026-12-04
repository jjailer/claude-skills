"""Run with: python3 -m unittest discover -s plugins/plan-explainer/tests

The renderer runs on every ExitPlanMode, so the failures that matter are the
ones you would pay for on every plan: a browser tab for a plan with nothing to
show, a diagram whose source arrives altered, a file dropped into the repo you
are planning in, and a crash that holds up the approval prompt.
"""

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
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.normpath(os.path.join(TESTS, "..", "hooks", "render.py"))

# render.py imports its sibling ledger.py, as it does when run from its own folder.
sys.path.insert(0, os.path.dirname(SCRIPT))
_spec = importlib.util.spec_from_file_location("render", SCRIPT)
render = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render)

PLAN_WITHOUT_EXPLAINER = """# Fix the login timeout

## Context
The session expires early.

## Verification
Run the suite.
"""

PLAN_WITH_EXPLAINER = """# Scheduled send: queue messages for later

## Context
Users want to send later.

## Explainer

### Code map
```mermaid
flowchart LR
  A[compose]:::changed --> B[(scheduled_messages)]:::data
```

### Decisions
Chose a table over a cron entry.

## Verification
Run the suite.
"""

EXPECTED_EXPLAINER = """### Code map
```mermaid
flowchart LR
  A[compose]:::changed --> B[(scheduled_messages)]:::data
```

### Decisions
Chose a table over a cron entry."""

HOSTILE = """### Escapes
A plan can quote HTML: </script><script>alert(1)</script>, </SCRIPT x>, <!-- and &amp;.
```mermaid
flowchart LR
  A -->|"a < b && c > d"| B
```"""

TITLE_CASES = {
    "Plan: Fix the login timeout": "Fix the login timeout",
    "ui-ux #186 — Key-generation errors lose their DCError code": (
        "Key-generation errors lose their DCError code"
    ),
    "ui-ux #167 (new): Title loading chrome: a readiness bar and a per-launch quip": (
        "Title loading chrome"
    ),
    "ui-ux #143 (+ #131) — settle the server restore before play": (
        "settle the server restore before play"
    ),
    "Workflows × /test-ui — concurrency answer + confirming experiment": (
        "Workflows × /test-ui"
    ),
    "Plan-mode explainer: keep plan mode, render with a hook": "Plan-mode explainer",
    "Rename `a:b` key": "Rename `a:b` key",
    (
        "ui-ux #161 — Leaving Play during the “Stay” seconds strands the label, "
        "and the tap deals the next hand"
    ): "Leaving Play during the “Stay” seconds strands the label",
}

DOCUMENT_TAG = re.compile(r"<(!doctype|html|head|body)[\s>]", re.IGNORECASE)
# A browser ends a script block at `</script` plus whitespace, `/` or `>`, in any case.
EMBEDDED_JSON = re.compile(
    r'<script type="application/json" id="explainer-source">(.*?)</script[\s/>]',
    re.DOTALL | re.IGNORECASE,
)


def run_hook(payload, cwd):
    env = dict(os.environ, PLAN_EXPLAINER_NO_OPEN="1")
    return subprocess.run(
        [sys.executable, SCRIPT],
        input=payload if isinstance(payload, str) else json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=cwd,
        env=env,
        timeout=30,
        check=False,
    )


class HookCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.plans = os.path.join(self.tmp, "plans")
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.plans)
        os.makedirs(self.repo)
        self.plan_path = os.path.join(self.plans, "eager-bubble.md")

    def exit_plan_mode(self, plan=None, plan_file_path=None):
        tool_input = {}
        if plan is not None:
            tool_input["plan"] = plan
        if plan_file_path is not None:
            tool_input["planFilePath"] = plan_file_path
        return run_hook(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "ExitPlanMode",
                "permission_mode": "plan",
                "tool_input": tool_input,
            },
            self.repo,
        )


class ExplainerExtraction(unittest.TestCase):
    def test_stops_at_the_next_level_two_heading_and_keeps_subsections(self):
        self.assertEqual(
            render.extract_explainer(PLAN_WITH_EXPLAINER), EXPECTED_EXPLAINER
        )

    def test_a_plan_without_an_explainer_section_has_none(self):
        self.assertIsNone(render.extract_explainer(PLAN_WITHOUT_EXPLAINER))

    def test_a_level_two_heading_inside_a_code_fence_does_not_end_the_section(self):
        plan = (
            "# P\n\n## Explainer\n\n### Example\n```markdown\n## Not a heading\n```\n"
            "After the fence.\n\n## Verification\nRun it.\n"
        )
        self.assertEqual(
            render.extract_explainer(plan),
            "### Example\n```markdown\n## Not a heading\n```\nAfter the fence.",
        )

    def test_an_explainer_heading_quoted_in_an_earlier_fence_is_not_the_section(self):
        plan = (
            "# P\n\n## Context\n```markdown\n## Explainer\nquoted\n```\n\n"
            "## Explainer\nreal\n"
        )
        self.assertEqual(render.extract_explainer(plan), "real")

    def test_crlf_line_endings_still_find_the_section(self):
        plan = "# P\r\n\r\n## Explainer\r\nbody\r\n\r\n## Verification\r\nRun it.\r\n"
        self.assertEqual(render.extract_explainer(plan), "body")

    def test_any_heading_that_starts_with_explainer_opens_the_section(self):
        plan = "# P\n\n## Explainer (draft)\nbody\n"
        self.assertEqual(render.extract_explainer(plan), "body")

    def test_a_trailing_level_one_heading_ends_the_section(self):
        plan = "# P\n\n## Explainer\nbody\n\n# Appendix\nnot explainer\n"
        self.assertEqual(render.extract_explainer(plan), "body")


class PageTitle(unittest.TestCase):
    """Headings from real plans. The cut-at-the-first-colon rule named 13 of 106 "Plan"."""

    def test_titles_name_the_change_not_the_label_in_front_of_it(self):
        for heading, expected in TITLE_CASES.items():
            with self.subTest(heading=heading):
                self.assertEqual(render.page_title(heading), expected)


class NamedExplainer(HookCase):
    """A heading-derived title can only trim: "ui-ux #183: the crash-reporting switch is
    hard to engage" became "the crash-reporting switch is hard to engage"."""

    def page_title_for(self, plan):
        self.exit_plan_mode(plan, self.plan_path)
        with open(os.path.join(self.plans, "eager-bubble.artifact.html")) as fh:
            return re.search(r"<title>(.*?)</title>", fh.read()).group(1)

    def test_a_name_on_the_explainer_heading_titles_the_page(self):
        plan = "# ui-ux #183: the switch is hard to engage\n\n## Explainer: Crash Toggle Row\nbody\n"
        self.assertEqual(self.page_title_for(plan), "Crash Toggle Row")

    def test_a_bare_explainer_heading_falls_back_to_the_plan_heading(self):
        plan = "# Plan: Fix the login timeout\n\n## Explainer\nbody\n"
        self.assertEqual(self.page_title_for(plan), "Fix the login timeout")

    def test_the_name_is_escaped_like_any_other_title(self):
        plan = "# P\n\n## Explainer: Tags & <b>\nbody\n"
        self.assertEqual(self.page_title_for(plan), "Tags &amp; &lt;b&gt;")


class Outputs(HookCase):
    def test_a_plan_without_an_explainer_writes_nothing(self):
        result = self.exit_plan_mode(PLAN_WITHOUT_EXPLAINER, self.plan_path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(os.listdir(self.plans), [])

    def test_dropping_the_explainer_on_a_re_plan_removes_the_stale_pages(self):
        self.exit_plan_mode(PLAN_WITH_EXPLAINER, self.plan_path)
        result = self.exit_plan_mode(PLAN_WITHOUT_EXPLAINER, self.plan_path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(os.listdir(self.plans), [])

    def test_outputs_land_beside_the_plan_file_never_in_the_working_directory(self):
        result = self.exit_plan_mode(PLAN_WITH_EXPLAINER, self.plan_path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            sorted(os.listdir(self.plans)),
            ["eager-bubble.artifact.html", "eager-bubble.explainer.html"],
        )
        self.assertEqual(os.listdir(self.repo), [])

    def test_reads_the_plan_file_when_tool_input_carries_only_its_path(self):
        with open(self.plan_path, "w") as fh:
            fh.write(PLAN_WITH_EXPLAINER)
        result = self.exit_plan_mode(plan_file_path=self.plan_path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("eager-bubble.explainer.html", os.listdir(self.plans))

    def test_local_page_declares_utf8_and_the_artifact_page_is_a_bare_fragment(self):
        self.exit_plan_mode(PLAN_WITH_EXPLAINER, self.plan_path)
        with open(os.path.join(self.plans, "eager-bubble.explainer.html")) as fh:
            local = fh.read()
        with open(os.path.join(self.plans, "eager-bubble.artifact.html")) as fh:
            fragment = fh.read()
        self.assertTrue(local.lower().startswith("<!doctype html>"))
        self.assertIn('<meta charset="utf-8">', local)
        self.assertIsNone(DOCUMENT_TAG.search(fragment))


class Embedding(HookCase):
    def test_markdown_survives_embedding_unchanged_even_when_it_quotes_html(self):
        plan = f"# Hostile\n\n## Explainer\n\n{HOSTILE}\n"
        self.exit_plan_mode(plan, self.plan_path)
        with open(os.path.join(self.plans, "eager-bubble.artifact.html")) as fh:
            page = fh.read()
        blobs = EMBEDDED_JSON.findall(page)
        self.assertEqual(
            len(blobs), 1, "the quoted </script> broke out of the data block"
        )
        self.assertEqual(json.loads(blobs[0]), HOSTILE)


def run_cli(args, cwd, config=None):
    # `--out` records the page under the config directory: never the real one.
    config = config or os.path.join(os.path.dirname(cwd), "config")
    return subprocess.run(
        [sys.executable, SCRIPT, *args],
        capture_output=True,
        text=True,
        cwd=cwd,
        env=dict(os.environ, PLAN_EXPLAINER_NO_OPEN="1", CLAUDE_CONFIG_DIR=config),
        timeout=30,
        check=False,
    )


class PublishHandoff(HookCase):
    """The model renders with the CLI, publishes an Artifact, then records that it did; the
    hook has to decide whether its own page is still wanted. Wrong either way costs a review:
    two pages for one plan, or none because the record outlived the page it described."""

    def setUp(self):
        super().setUp()
        self.out = os.path.join(self.tmp, "scratchpad")
        os.makedirs(self.out)
        self.marker = os.path.join(self.plans, "eager-bubble.published")

    def write_plan(self, plan):
        with open(self.plan_path, "w", encoding="utf-8") as fh:
            fh.write(plan)

    def render(self, plan=PLAN_WITH_EXPLAINER):
        self.write_plan(plan)
        return run_cli(["--plan", self.plan_path, "--out", self.out], self.repo)

    def publish(self, plan=PLAN_WITH_EXPLAINER):
        """The model's three steps, minus the publish call itself."""
        self.render(plan)
        return run_cli(["--plan", self.plan_path, "--published"], self.repo)

    def hook_opens(self, plan, as_text=True):
        """Whether the hook, run in-process on this plan, opens the local page."""
        tool_input = {"planFilePath": self.plan_path}
        if as_text:
            tool_input["plan"] = plan
        else:
            self.write_plan(plan)
        with mock.patch.object(render, "open_page") as open_page, mock.patch.object(
            sys, "stdin", io.StringIO(json.dumps({"tool_input": tool_input}))
        ), mock.patch.object(sys, "argv", [SCRIPT]), mock.patch.dict(os.environ):
            os.environ.pop("PLAN_EXPLAINER_NO_OPEN", None)
            self.assertEqual(render.main(), 0)
        return open_page.called

    def test_the_cli_writes_the_bare_fragment_into_the_out_directory_only(self):
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        fragment_path = os.path.join(self.out, "eager-bubble.artifact.html")
        self.assertEqual(result.stdout.strip(), fragment_path)
        with open(fragment_path, encoding="utf-8") as fh:
            fragment = fh.read()
        self.assertIsNone(DOCUMENT_TAG.search(fragment))
        self.assertEqual(
            json.loads(EMBEDDED_JSON.findall(fragment)[0]), EXPECTED_EXPLAINER
        )
        self.assertEqual(os.listdir(self.repo), [])

    def test_a_page_that_cannot_be_recorded_is_still_written_and_named(self):
        # The record only spares a prompt; losing it must not cost the publish.
        blocked = os.path.join(self.tmp, "not-a-folder")
        with open(blocked, "w", encoding="utf-8") as fh:
            fh.write("x")
        self.write_plan(PLAN_WITH_EXPLAINER)
        result = run_cli(
            ["--plan", self.plan_path, "--out", self.out], self.repo, config=blocked
        )
        fragment_path = os.path.join(self.out, "eager-bubble.artifact.html")
        self.assertEqual((result.returncode, result.stdout.strip()), (0, fragment_path))
        self.assertTrue(os.path.isfile(fragment_path))
        self.assertIn("not recorded", result.stderr)

    def test_the_cli_fails_loudly_on_a_plan_with_no_explainer(self):
        for step in (["--out", self.out], ["--published"]):
            with self.subTest(step=step[0]):
                self.write_plan(PLAN_WITHOUT_EXPLAINER)
                result = run_cli(["--plan", self.plan_path, *step], self.repo)
                self.assertEqual(result.returncode, 1)
                self.assertIn("no `## Explainer` section", result.stderr)
                self.assertEqual(os.listdir(self.out), [])
                self.assertFalse(os.path.exists(self.marker))

    def test_the_hook_opens_the_local_page_when_nothing_was_published(self):
        self.assertTrue(self.hook_opens(PLAN_WITH_EXPLAINER))

    def test_rendering_alone_does_not_silence_the_hook(self):
        # The publish call can fail or be refused after the render succeeded.
        self.render()
        self.assertTrue(self.hook_opens(PLAN_WITH_EXPLAINER))

    def test_the_hook_stays_quiet_for_the_page_that_was_published(self):
        self.assertEqual(self.publish().returncode, 0)
        self.assertFalse(self.hook_opens(PLAN_WITH_EXPLAINER))

    def test_the_hook_stays_quiet_when_it_reads_the_plan_from_the_file(self):
        self.publish()
        self.assertFalse(self.hook_opens(PLAN_WITH_EXPLAINER, as_text=False))

    def test_a_link_line_added_outside_the_explainer_keeps_the_hook_quiet(self):
        self.publish()
        linked = PLAN_WITH_EXPLAINER.replace(
            "## Context", "Explainer: https://claude.ai/artifact/x\n\n## Context"
        )
        self.assertFalse(self.hook_opens(linked))

    def test_the_hook_opens_again_when_the_published_page_went_stale(self):
        changes = {
            "explainer edited": ("over a cron entry", "over a queue"),
            "explainer renamed": ("## Explainer", "## Explainer: Send Later"),
            "plan retitled": ("# Scheduled send:", "# Send later:"),
        }
        for label, (old, new) in changes.items():
            with self.subTest(label):
                self.publish()
                self.assertTrue(self.hook_opens(PLAN_WITH_EXPLAINER.replace(old, new)))

    def test_an_unreadable_marker_opens_the_page_instead_of_crashing(self):
        self.publish()
        with open(self.marker, "wb") as fh:
            fh.write(b"\xff\xfe not utf-8")
        self.assertTrue(self.hook_opens(PLAN_WITH_EXPLAINER))

    def test_dropping_the_explainer_removes_the_marker_with_the_pages(self):
        self.publish()
        self.assertTrue(os.path.exists(self.marker))
        result = self.exit_plan_mode(PLAN_WITHOUT_EXPLAINER, self.plan_path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(os.listdir(self.plans), ["eager-bubble.md"])


class NeverBlocks(HookCase):
    def test_malformed_input_does_not_block_exit_plan_mode(self):
        result = run_hook("not json", self.repo)
        self.assertNotEqual(result.returncode, 2)

    def test_bad_arguments_do_not_block_exit_plan_mode(self):
        # Arguments switch the script to its CLI, whose usage errors would otherwise exit 2.
        result = run_cli(["--no-such-flag"], self.repo)
        self.assertEqual(result.returncode, 1, result.stderr)

    def test_a_missing_plan_file_does_not_block_exit_plan_mode(self):
        result = self.exit_plan_mode(plan_file_path=os.path.join(self.plans, "gone.md"))
        self.assertNotEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
