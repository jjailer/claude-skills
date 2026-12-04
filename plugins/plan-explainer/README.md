# plan-explainer

A teaching companion for plan mode. Alongside the plan (what will change), the model writes an
explainer: how the relevant code works today and why the plan changes it this way, with keyed
Mermaid diagrams and technical terms glossed in plain language. You read it in the browser while
the approval prompt waits.

## Why it attaches to plan mode instead of replacing it

Plan mode's read-only rule is enforced by Claude Code's permission layer: edits are blocked until
you approve, and a hook cannot unblock them. A skill running in auto mode could copy plan mode's
workflow, but not that guarantee — auto mode reviews calls with a classifier; it does not refuse
them. So the explainer is written into the one file plan mode allows (the plan), and a hook takes it
from there.

## Components

| Piece | What it does |
|---|---|
| `plan-explainer` skill | How to write the explainer: when to skip it, its five parts (code map, flow, design decisions as small decision records with the road not taken, takeaways with a check-yourself question, glossary), verbose diagram labels and keys, and the gloss-every-term-on-first-use rule. |
| `render.py` hook (PreToolUse on `ExitPlanMode`) | Takes the plan's `## Explainer` section and writes two pages beside the plan file. It opens one in your browser unless the model already published this explainer as an Artifact. For a plan with no explainer, it writes nothing and removes any pages an earlier version of the plan left behind. |
| `render.py --plan <file> --out <dir>` | The same renderer, run by the model before `ExitPlanMode`. It writes the Artifact page into `<dir>` for publishing. It also records the page's digest, which is how `approve.py` later knows the file. |
| `render.py --plan <file> --published` | Run by the model once the Artifact is up. It leaves `<plan>.published`, a digest of the page, so the hook knows not to open a second one. |
| `approve.py` hook (PermissionRequest, and PostToolUse on the publish) | Answers the permission prompts the review loop would otherwise raise in plan mode: publishing the rendered page, and answering and resolving comments on it. After a publish it records which Artifact the page went to. See [Permission prompts in plan mode](#permission-prompts-in-plan-mode). |
| `ledger.py` | The two records the approvals rest on, kept in `~/.claude/plan-explainer/`: the pages `render.py` wrote, and the Artifacts they were published to. |

The two pages are `<plan>.explainer.html`, a full document for the browser, and
`<plan>.artifact.html`, the same page as a fragment for the Artifact tool, which supplies its own
doctype and head.

## Reviewing on the Artifact

When the session can publish Artifacts, the model publishes the explainer as a private one before
it asks for approval, and puts the link and the Artifact's slug in the plan:

```markdown
# Plan: Scheduled send
Explainer: https://claude.ai/artifact/…
Artifact slug: 0a1b2c3d-…
```

The link is for you. The slug is how the model names the Artifact in later calls, and it isn't part
of the link, so the plan keeps both.

Comment on the page with **Send to Claude**, then reject the plan in the terminal (an empty
rejection is enough). The model reads the comment threads, revises the plan and the explainer,
republishes to the same link, and replies on each thread with what changed.

A comment sent to Claude is delivered to the session that published the page, with all of its
context. The session can't act on it while the approval prompt is up, which is why you reject the
plan to hand control back. A comment left without Send to Claude still gets read, but the model
has to ask you before it can see it.

The hook opens the local page whenever the plan doesn't render to the page that was recorded as
published: nothing was published, publishing failed, or the plan changed afterwards. So a missed
step costs a second page, never the only one.

## Permission prompts in plan mode

Plan mode asks before every call to an MCP tool that isn't read-only. An allow rule in your settings
doesn't stop that prompt, and neither does choosing "don't ask again", which saves a rule plan mode
then ignores ([claude-code#104446](https://github.com/anthropics/claude-code/issues/104446)).
Without help, the review loop prompts once per publish and once per comment reply.

The `approve.py` hook answers those prompts for you. It approves, in plan mode only:

| Call | Approved when |
|---|---|
| `mcp__claude-artifacts__publish_files` | the call publishes one file, served as `index.html`, whose contents are a page `render.py` wrote; it removes nothing (no `remove`, no `mode: "replace"`); and it goes to a new Artifact, or to one an explainer was already published to that is still private to you (`shared_live` absent or `owner`) |
| `mcp__claude-artifacts__reply_comment`, `resolve_comment` | the Artifact is one an explainer was published to, private to you when it last went out |

Anything else gets the prompt it would have had: a publish of any other file, a republish onto some
other Artifact or one you have shared, a comment call on any other Artifact, a call carrying an
argument the hook doesn't know, any other Artifact tool (`publish_version`, `edit_version`,
`delete_artifact`), and every call outside plan mode, where your own rules and mode decide. The hook
can grant or stay silent; it never denies.

Reading comments is untouched. `read_comments` doesn't prompt. `read_all_comments` still asks, in
every mode: that prompt is the Artifact server's consent check before the model sees comments
nobody sent to it, not plan mode's, so the hook leaves it alone.

### What the hook goes by

What a call says about itself decides nothing. The hook checks two records in
`~/.claude/plan-explainer/` (under `CLAUDE_CONFIG_DIR` if you set one), and the arguments of the
call being approved can create neither:

- **`pages/<sha256>`**: written by `render.py --out` for the file it just wrote. A publish is the
  explainer when the file's bytes hash to a recorded digest. The file's name and location count for
  nothing, so a hand-written `x.artifact.html`, a rendered page edited afterwards, and a link to
  some other file all get the prompt. So does a relative path, or a file over 8 MB.
- **`artifacts/<slug>`**: written after a `publish_files` call, from the slug in the server's
  *result*, when the file was a recorded page and the result says the Artifact is private to you.
  Any later result from a publishing tool that doesn't say so removes the record.

Each record is an empty file named for what it records. They aren't tied to a session, so a plan
picked up tomorrow republishes to the Artifact on its `Artifact slug:` line without a prompt.

Limits worth knowing:

- **A recorded page is a standing approval.** Any page `render.py --out` ever wrote can be
  published in plan mode without a prompt, to a new private Artifact or onto any explainer's
  Artifact, not only its own plan's. The contents are always the page template around Markdown the
  model wrote, since that is all the renderer produces.
- **Sharing is noticed at the next publish, not before.** Share an explainer's Artifact and the
  hook still approves replies on it until a publish or edit reports the change. A republish to it
  prompts, because the model must pass `shared_live` to make it.
- **Explainers published before version 1.6.0 have no record.** The first republish to one prompts;
  approving it records the Artifact, and the prompts stop. The same goes for any private Artifact
  you approve publishing a rendered page onto: from then on it counts as an explainer's.
- **The records are never pruned.** Each render and each explainer Artifact leaves one empty file.
  Delete the directory whenever you like: the cost is one prompt per explainer to rebuild it.
- **The check and the upload read the file separately.** Something that can rewrite the page in
  between could publish other contents, but it would already need write access plan mode withholds.
- **The server is trusted by name.** The hook goes by the tool names `mcp__claude-artifacts__…`, so
  another MCP server you register as `claude-artifacts` would get the same answers.

A `deny` rule of yours still wins over the hook: Claude Code removes a denied tool before any hook
sees it. An `ask` rule does not. The hook answers the prompt whatever raised it, so in plan mode an
`ask` rule on one of these three tools is approved like any other request that passes the checks
above; use `deny`, or disable the plugin, to keep a prompt there. This rests on behaviour Claude Code
doesn't document: checked on 2.1.336, a `PermissionRequest` hook's "allow" is honoured in plan mode
where an allow rule and a `PreToolUse` "allow" are not. If a later version changes that, the prompts
come back and nothing else breaks.

## Writing one

The model appends this to the plan file; the skill has the full rules.

````markdown
## Explainer: Render With a Hook

### Code map
**Question this answers:** what turns the plan into a page?
```mermaid
flowchart TD
  H(["Claude Code<br/>runs the hook on ExitPlanMode"]):::external -->|"tool_input.plan"| R["hooks/render.py: main()<br/>cuts out the Explainer"]:::new
  R -->|"writes the rendered page"| P[("plan.explainer.html<br/>opened in your browser")]:::data
```
*Key: stadium = outside this codebase; cylinder = a file on disk.*

### Design decisions
#### Render in the page, not in Python
- **Chose:** `marked` (a JavaScript Markdown parser), loaded by the page from a CDN.
- **Over:** a Python Markdown library, which every machine would have to install beside the hook.
- **Flip signal:** the page has to render offline.

(No **Pattern:** line: no established name fits this one, so the record leaves it out.)

### Takeaways
- A script that must run before anything is set up should need nothing installed. You'll meet
  the same trade in git hooks and bootstrap scripts.

<details><summary>Check yourself: why does the page need a network connection?</summary>

The hook stays standard-library-only, so the parser comes from a CDN. Offline, the page shows the
explainer as plain text. That is the price of the choice.

</details>
````

The name after `Explainer:` titles the page and the Artifact. Leave it off and the title is the
plan's `#` heading, minus any leading label (`Plan:`, `ui-ux #183:`).

In a `flowchart` or `stateDiagram-v2`, tag nodes with `:::new`, `:::changed`, `:::existing`,
`:::external` or `:::data`. The page colours them and draws the key under the diagram.

## Legibility

Built for dark mode first, and correct in light mode and with an explicit theme toggle:

- Every colour in the page's CSS is a token with a light and a dark value. Each text pair is at
  least 4.5:1 in both themes, and each line or stroke is at least 3:1 (WCAG AA).
- Mermaid draws with the active theme's tokens and redraws when the theme changes. Role colours
  come from the page, never from the diagram source, so no diagram can pick a colour that reads in
  one theme only. Mermaid still hard-codes a few colours of its own inside the SVG for diagram
  features the explainer rarely uses.
- Diagrams draw after the web font loads, so labels are never sized for the fallback font and
  clipped.
- A wide diagram shrinks to 80% of natural size at most, then scrolls sideways under a visible hint.

The page loads `DOMPurify`, `marked`, `highlight.js` and `mermaid` from pinned CDN URLs with
Subresource Integrity hashes, and IBM Plex from Google Fonts, which cannot carry one. It needs a
network connection; offline, the explainer shows as plain text. Plans quote issue and repo text, so
the rendered HTML is sanitized with DOMPurify: a script or event handler in the explainer never
runs.

## Requirements and settings

- `python3` on `PATH` (stdlib only).
- `PLAN_EXPLAINER_NO_OPEN=1` writes the pages without opening a browser. On Linux the page opens
  only when `DISPLAY` or `WAYLAND_DISPLAY` is set, so a console browser never holds up the hook.
- The pages land beside the plan file: `~/.claude/plans/` unless your `plansDirectory` setting
  says otherwise. Point that inside a repo and the pages land in the repo too.

The hook never blocks: errors exit 1 (reported, not blocking), never 2.

## Tests

```bash
python3 -m unittest discover -s plugins/plan-explainer/tests
```
