#!/usr/bin/env python3
"""Answer the plan-mode permission prompts of the explainer's review loop.

Plan mode asks before every call to an MCP tool that isn't read-only, and an
allow rule in settings does not change that; neither does a PreToolUse hook's
"allow". A PermissionRequest hook's does. So this hook approves, in plan mode
only, the calls the skill's review loop makes: publishing the page render.py
wrote, and answering and resolving the comments left on it.

What a call says about itself decides nothing. The two facts an approval
needs come from ledger.py's records, which the arguments of the call being
approved cannot create:

- The page is the renderer's when its bytes match a digest render.py recorded
  as it wrote them. The file's name and path count for nothing.
- An Artifact is the explainer's when the server said so. On PostToolUse, a
  publish of a recorded page records the slug in the *result*, and only while
  the Artifact is private to its owner.

Forgetting is broader than recording, and has to stay so: any publishing
tool's result that doesn't say the Artifact is private forgets its slug,
whatever was published.

So the publish is approved as one recorded page, served as the index, taking
nothing away, to a new Artifact or a recorded one. A reply or a resolve is
approved on a recorded Artifact. Approving a call approves all of it, so an
argument this script doesn't know is a reason to ask. The same script handles
both events.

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

import ledger

PUBLISH = "mcp__claude-artifacts__publish_files"
COMMENT_TOOLS = frozenset(
    {
        "mcp__claude-artifacts__reply_comment",
        "mcp__claude-artifacts__resolve_comment",
    }
)
# Every tool whose result reports who can see an Artifact.
PUBLISHING_TOOLS = frozenset(
    {
        PUBLISH,
        "mcp__claude-artifacts__publish_version",
        "mcp__claude-artifacts__edit_version",
    }
)
# The arguments an approved call may carry. `contract` and the file entry's
# `uri` are left out on purpose: each changes what is published or how.
PUBLISH_KEYS = frozenset(
    {
        "files",
        "slug",
        "base_version",
        "title",
        "icon",
        "label",
        "mode",
        "remove",
        "shared_live",
        "artifact_title",
    }
)
FILE_KEYS = frozenset({"as", "path"})
COMMENT_KEYS = frozenset({"slug", "thread", "text", "continues_reply_id"})
INDEX = "index.html"
PRIVATE = "owner"
ALLOW = {
    "hookSpecificOutput": {
        "hookEventName": "PermissionRequest",
        "decision": {"behavior": "allow"},
    }
}


def publishes_the_page_as_the_index(tool_input):
    """The half of the check both events share: what is being published."""
    files = tool_input.get("files")
    if not isinstance(files, list) or len(files) != 1:
        return False
    entry = files[0]
    return (
        isinstance(entry, dict)
        and entry.get("as") == INDEX
        and ledger.is_rendered_page(entry.get("path"))
    )


def publish_is_approved(tool_input):
    if not PUBLISH_KEYS.issuperset(tool_input):
        return False
    # "replace" drops every file the call doesn't name, as `remove` does by name.
    if tool_input.get("remove") or tool_input.get("mode", "patch") != "patch":
        return False
    # Absent when the Artifact is new or private; otherwise it names who
    # already sees the Artifact, and a new version reaches them unreviewed.
    if tool_input.get("shared_live", PRIVATE) != PRIVATE:
        return False
    # No slug is a new Artifact, which starts private. A slug has to be one
    # the server gave an explainer, or this would overwrite any page at all.
    if "slug" in tool_input and not ledger.is_explainer_artifact(tool_input["slug"]):
        return False
    if not publishes_the_page_as_the_index(tool_input):
        return False
    return FILE_KEYS.issuperset(tool_input["files"][0])


def approves(event):
    # Outside plan mode the user's own rules and mode decide; this adds nothing there.
    if event.get("permission_mode") != "plan":
        return False
    tool_name = event.get("tool_name")
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return False
    if tool_name in COMMENT_TOOLS:
        return COMMENT_KEYS.issuperset(tool_input) and ledger.is_explainer_artifact(
            tool_input.get("slug")
        )
    return tool_name == PUBLISH and publish_is_approved(tool_input)


def published_artifact(tool_response):
    """The server's account of the Artifact, from the first block of the result that
    holds one. An error result has no such block, so a failed publish records nothing."""
    for block in tool_response if isinstance(tool_response, list) else []:
        text = block.get("text") if isinstance(block, dict) else None
        try:
            artifact = json.loads(text) if isinstance(text, str) else None
        except ValueError:
            continue
        if isinstance(artifact, dict) and "slug" in artifact:
            return artifact
    return None


def is_private(artifact):
    """Only an explicit "owner" counts. `folder_audience` is who sees the folder the
    Artifact sits in; absent, there is no folder to widen it."""
    return (
        artifact.get("read") == PRIVATE
        and artifact.get("folder_audience", PRIVATE) == PRIVATE
    )


def keep_records(event):
    tool_name = event.get("tool_name")
    if tool_name not in PUBLISHING_TOOLS:
        return
    artifact = published_artifact(event.get("tool_response"))
    if artifact is None:
        return
    # The slug the model asked for is a claim; the one in the result is what happened.
    if not is_private(artifact):
        ledger.forget_artifact(artifact["slug"])
        return
    tool_input = event.get("tool_input")
    # No check of the arguments' names here, unlike an approval: the call has
    # run, and the uploader may have filled in fields of its own by now.
    if (
        tool_name == PUBLISH
        and isinstance(tool_input, dict)
        and publishes_the_page_as_the_index(tool_input)
    ):
        ledger.record_artifact(artifact["slug"])


def main():
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict):
            return 0
        name = event.get("hook_event_name")
        if name == "PermissionRequest" and approves(event):
            print(json.dumps(ALLOW))
        elif name == "PostToolUse":
            keep_records(event)
    except Exception:  # noqa: BLE001, S110
        # Broad on purpose: a traceback here shows as a hook error on the prompt.
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
