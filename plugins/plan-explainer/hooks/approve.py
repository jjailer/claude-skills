#!/usr/bin/env python3
"""Answer the plan-mode permission prompts of the explainer's review loop.

Plan mode asks before every call to an MCP tool that isn't read-only, and an
allow rule in settings does not change that; neither does a PreToolUse hook's
"allow". A PermissionRequest hook's does. So this hook approves, in plan mode
only, the calls the skill's review loop makes: publishing the page render.py
wrote, and answering and resolving the comments left on it.

The publish is recognised by its shape: one file, named as `output_paths` in
render.py names the Artifact page, added to an Artifact only its owner can see
and taking nothing away from it. The name is all that says the file is the
explainer. The comment tools carry no file, so any call to them in plan mode
is approved, whichever Artifact it is for.

Reading comments is left alone. `read_comments` never prompts, and the prompt
on `read_all_comments` is the Artifact server's consent check on comments
nobody sent to Claude, raised in every mode: not plan mode's, so not this
hook's to answer.

It can grant and it can stay silent; it never denies. Printing nothing leaves
the prompt exactly as it would be without this hook, and so does every failure,
because a hook error on a prompt is worse than the prompt.
"""

import json
import sys

PUBLISH = "mcp__claude-artifacts__publish_files"
COMMENT_TOOLS = frozenset(
    {
        "mcp__claude-artifacts__reply_comment",
        "mcp__claude-artifacts__resolve_comment",
    }
)
PAGE_SUFFIX = ".artifact.html"
ALLOW = {
    "hookSpecificOutput": {
        "hookEventName": "PermissionRequest",
        "decision": {"behavior": "allow"},
    }
}


def is_rendered_page(entry):
    path = entry.get("path") if isinstance(entry, dict) else None
    return isinstance(path, str) and path.endswith(PAGE_SUFFIX)


def publishes_only_the_page(tool_input):
    files = tool_input.get("files")
    if not isinstance(files, list) or len(files) != 1:
        return False
    # "replace" drops every file the call doesn't name, as `remove` does by name.
    if tool_input.get("remove") or tool_input.get("mode", "patch") != "patch":
        return False
    # Absent on a first publish, which is private; on a republish it names who
    # already sees the Artifact, and a new version reaches them unreviewed.
    if tool_input.get("shared_live", "owner") != "owner":
        return False
    return is_rendered_page(files[0])


def approves(event):
    if event.get("hook_event_name") != "PermissionRequest":
        return False
    # Outside plan mode the user's own rules and mode decide; this adds nothing there.
    if event.get("permission_mode") != "plan":
        return False
    tool_name = event.get("tool_name")
    if tool_name in COMMENT_TOOLS:
        return True
    tool_input = event.get("tool_input")
    return (
        tool_name == PUBLISH
        and isinstance(tool_input, dict)
        and publishes_only_the_page(tool_input)
    )


def main():
    try:
        event = json.load(sys.stdin)
        if isinstance(event, dict) and approves(event):
            print(json.dumps(ALLOW))
    except Exception:  # noqa: BLE001, S110
        # Broad on purpose: a traceback here shows as a hook error on the prompt.
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
