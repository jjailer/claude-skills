---
name: plan-explainer
description: Teach the plan while you write it — an `## Explainer` appendix in the plan file that walks the relevant code and the design decisions (the roads not taken, and the named patterns behind them) with keyed, verbosely labelled Mermaid diagrams, in technical language with a plain-language gloss in parentheses. It is rendered to a dark-mode-legible page and published as a private Artifact for review before the plan goes up for approval, and the comments left on it are read back into the session; without an Artifact tool, a hook opens the page locally. Use in plan mode for any non-trivial plan, before calling ExitPlanMode, and when the user asks to "explain the plan", "diagram the design", or "teach me how this works".
---

# plan-explainer

The plan says what will change. The explainer says **how the code works today, and why the plan
changes it this way** — for a reader who wants to learn the system, not just approve the diff.

## When

Write one when the plan touches more than one file, adds a contract, or makes a decision with a
road not taken. Skip it for routine work: a rename, a one-line fix, a config tweak. An explainer on
every plan teaches the reader to skim them.

## Where

Append it to the plan file as the **last** section, under `## Explainer: <Name>`, where the name
is two to four words in title case that name the change (`## Explainer: Crash Toggle Row`). The
name becomes the page's and the Artifact's title; a bare `## Explainer` falls back to a trimmed
plan heading, which reads as a sentence. The renderer takes everything from that heading to the
next `#` or `##` heading outside a code fence, so use `###` and deeper inside it. Plan mode lets
you write only the plan file; **Publish for review** below and the hook on ExitPlanMode take it
from there, and the hook removes the old page if a re-plan drops the section.

## Shape

Five parts, in this order. Leave out a part that has nothing true to say. The reader wants to come
away a better engineer, not just informed about this diff: the decisions and takeaways are where
that happens, so spend the words there. Scale depth to the plan: a two-file change may earn one
decision and no quiz; padding teaches the reader to skim.

1. **`### Code map`** — the files and symbols this plan touches, and the ones it depends on, as one
   diagram; over the node cap, drop dependencies before touched files. Then two or three sentences
   on the structure it shows. End with **Read first:** the two or three files to open first, in
   order, each with what to look for in it.
2. **`### How it flows`** — the runtime path the change sits on: a `sequenceDiagram` for calls across
   components, a `stateDiagram-v2` for a lifecycle, a `flowchart` for branching logic. One diagram
   per question; two flows get two diagrams.
3. **`### Design decisions`** — the forks in the road, each as a small decision record:

   ```markdown
   #### Keep the key instead of deleting it
   - **Chose:** what the plan does.
   - **Over:** each real alternative, and in one line why it loses *here*.
   - **Pattern:** the established name (with its gloss), and its source if you are sure of it.
   - **Flip signal:** the concrete condition under which the road not taken would win.
   ```

   Keep the `- ` bullets: Markdown joins consecutive lines into one paragraph, so without them the
   fields render as a single run-on block.

   - **No real alternative, no decision.** If nothing credible was passed over, cut the entry.
   - **Up to four in full.** Give the most instructive forks the full record; put the rest under
     `#### Smaller calls`, one line each. Never invent a fork to fill the section.
   - **Pattern only when a real one fits** — *make-before-break*, *mechanism vs. policy*,
     *graceful degradation*: names the reader can search for. No established name fits? Drop the
     line rather than stretch one, or label your own wording "informally, …". Cite the book, paper
     or doc that names it only when you are sure; omit the source rather than guess.
4. **`### Takeaways`** — one to three lessons that generalise *past this codebase*, one sentence
   each, saying where else the reader will meet them ("you'll see this again wherever two writers
   share one file"). Don't restate a decision's **Pattern:** line; say what to carry away from it.
   Then one or two **check yourself** questions with the answer folded away, so the reader recalls
   before reading (*retrieval practice*: recalling an idea fixes it better than re-reading it):

   ```markdown
   <details><summary>Check yourself: why does only <code>save_profile()</code> move threads?</summary>

   The answer, in markdown, after a blank line.

   </details>
   ```

   Ask about the decisions the explainer taught, not a fact it never stated. Inside `<summary>`,
   Markdown does not render: write `<code>` instead of backticks.
5. **`### Glossary`** — a table with one row for every term glossed inline, so the reader has one
   place to review them. The row may say more than the inline gloss did.

## Diagrams

- **One question per diagram, about 12 nodes at most.** A diagram that answers two questions answers
  neither. Say the question on the line directly above the block:
  `**Question this answers:** what runs when the plan goes up for approval?`
- **Fit the column.** The page is narrow and Mermaid wraps a label only at `<br/>`. In a flowchart
  prefer `TD` to `LR`, and keep about three nodes side by side; in a sequence diagram, break a
  long participant alias with `<br/>`.
- **Verbose labels: the real symbol, then its role**, on two lines of about six words each. The
  symbol is what the reader searches for; the role line lets them read the diagram without the
  code. Never a paraphrase alone ("the renderer"). **Label every edge** with what passes along it:
  the data, the call, or the event. The syntax differs by diagram type, and one type's syntax is
  an error in another:

  - `flowchart` — node `R["render.py: main()<br/>cuts out the Explainer"]`; edge
    `R -->|"section text, as JSON"| T`.
  - `stateDiagram-v2` — node `state "Player.save_profile()<br/>asks for a save" as Ask`; edge
    `Ask --> Defer : called off the main thread`.
  - `sequenceDiagram` — participant `participant W as TitleScreen._load<br/>(worker thread)`;
    message `W->>P: set_api_key() asks for a save`.

- **Colour by role, never by hand.** Tag `flowchart` and `stateDiagram-v2` nodes with these classes
  (no other diagram type takes them) — the page supplies colours checked for contrast in both
  themes and draws the key for you. In a flowchart, append `:::new` to the node; in a state
  diagram, write `class Ask new` on its own line.

  | Class | Means |
  |---|---|
  | `:::new` | added by this plan |
  | `:::changed` | modified by this plan |
  | `:::existing` | unchanged; shown for context |
  | `:::external` | outside this codebase: a library, service or person |
  | `:::data` | a stored record, file or table |

  Do not write `classDef`, `style`, `linkStyle` or an `%%{init}%%` block: a hand-picked colour reads
  in one theme only.
- **Key everything the role colours don't.** The page draws the role key; you write a key line
  directly under any diagram that uses anything else — a second arrow style (`-.->` in a flowchart;
  `-->>` replies beside `->>` calls in a sequence diagram), a shape that carries meaning (diamond,
  cylinder, stadium), or a subgraph. Spell each out in full words: *Key: solid arrow = direct call;
  dotted arrow = event fired later; diamond = a branch on the result; cylinder = a file on disk.*

## Language

- **Gloss every term of art in parentheses at its first appearance in prose — no exceptions:**
  "the hook is *idempotent* (safe to run twice: the second run changes nothing)". The gloss says
  what the term *means*, not just what it stands for: *GIL* (global interpreter lock: only one
  thread runs Python bytecode at a time). Glossing every later occurrence turns the page into
  noise, so gloss once; the glossary holds the rest.
- **What counts as a term of art:** pattern names, acronyms, a library's or framework's own
  concepts (*Kivy's Clock*), this codebase's domain words (*manifest*, *re-key*), and CS terms
  (*atomic rename*, *backpressure*). The bar: would a competent engineer new to *this* codebase
  and *this* subfield have to look it up? A term first seen in a heading or a diagram label is
  glossed at its first mention in prose.
- **Cite `file:symbol`**, never line numbers, which go stale.
- **Say how sure you are** when a claim rests on inference rather than code you read.
- Prose explains what the diagram cannot: the why, the constraint, the trade-off. Don't narrate a
  diagram node by node.

## Before ExitPlanMode

Reread the explainer once against this list:

- a term of art with no gloss at its first prose use, or no glossary row;
- a node label that is a paraphrase, or a symbol with no role line;
- an unlabelled edge or message;
- a diagram with no question line, or a shape or arrow style its key doesn't name;
- a decision with no **Over:** or **Flip signal:**, or a pattern name or source you aren't sure of;
- a `#` or `##` heading inside the explainer, which ends the rendered page early.

## Publish for review

This applies only to a plan that has an explainer; a routine plan publishes nothing. Do it before
ExitPlanMode, when the session has a tool that publishes an Artifact from a file. With no such
tool, skip this section: the hook opens a local page instead.

`render.py` sits in the plugin's `hooks/` folder, two levels above this skill's base directory.

1. Render the page into the session's scratchpad directory. The command prints the path of the
   file to publish:

   ```bash
   python3 "<skill base directory>/../../hooks/render.py" --plan "<plan file>" --out "<scratchpad>"
   ```

2. Publish that file as a private Artifact with `icon: "diagram"`. If the plan file already has an
   `Explainer:` link, republish to that Artifact so the link stays the same, naming it by the
   slug on the plan's `Artifact slug:` line. Publish the file step 1 printed, unchanged, from its
   path, alone and served as `index.html`, with no `remove` and no `mode`: that is the call the
   plugin approves in plan mode, and any other shape, or a file edited after step 1, stops at a
   permission prompt.
3. Write two lines under the plan's title, outside the explainer section, from the publish
   result: `Explainer: <url>` and `Artifact slug: <slug>`. The plan file survives context
   compaction, so these are how a later turn finds the Artifact again: the link is for the user,
   and the slug is what every later call names it by. The link does not contain the slug.
4. Record that the page went out, so the hook opens nothing:

   ```bash
   python3 "<skill base directory>/../../hooks/render.py" --plan "<plan file>" --published
   ```

5. Call ExitPlanMode.

If step 1 or 2 fails or is refused, don't retry and don't run step 4: go straight to ExitPlanMode
and say in one line that the Artifact wasn't published. The hook opens the local page, as it does
for any page step 4 didn't record. Changed the explainer or the plan's title after step 2? Run
steps 1, 2 and 4 again, or the hook opens the local page beside a stale Artifact.

## When the plan comes back

The user reviews on the Artifact and comments there. A comment they send to Claude reaches this
session, but a session waiting at the approval prompt doesn't act on it, and a plain comment is
never delivered. So read the threads yourself when the plan is rejected, or when the user mentions
comments or feedback on the explainer:

1. Read the Artifact's comment threads **before** revising anything. The first read returns the
   threads the user sent to Claude. If the user says they left other comments, or the rejection
   gives no feedback and no thread came back, call the tool the result names for the rest; it
   asks the user first.
2. Treat each comment as the user's feedback on the plan, anchored to the passage it sits on.
   Feedback typed in the terminal wins where the two disagree.
3. Revise the plan and the explainer, then repeat **Publish for review** so the same link shows
   the new version.
4. Reply on each thread the user sent to Claude with what changed, in a sentence, and resolve
   the ones you addressed. Do this while still in plan mode: the reply is how the user sees on
   the page that a comment was handled. Name the Artifact by the slug on the plan's `Artifact slug:`
   line, not by its link: the plugin approves these calls by slug. A plain comment's thread can't
   be answered from the session, so say in the terminal which of those you acted on.

## After approval

Start the work. Don't publish or open the page again, since a second page mid-task is a
distraction.
