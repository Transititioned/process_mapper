# Implementation report

22 December 2026

## Result

The app takes a messy description to a clarified model, map, narrative and register, and it runs without an API key. The one part not proven is live AI: no credential was available, so **the Claude path has never made a real call**. It was tested only against a stand-in client.

## What was tested

| Check | Result |
|---|---|
| Python tests (`python -m pytest`) | 107 passed |
| Browser tests (`npm run e2e`, real server and Chromium) | 16 passed |
| Clean install from a built wheel into an empty environment | App and assets served |
| Real Gradio app in one process, driven in Chromium | Built a map, changed view, collapsed Finance; no page errors |
| Visual review of the screenshots in this folder | Done by the author, not by users |

The commission's acceptance journey is covered step by step in `tests/e2e/workshop.test.mjs`. `geometry.test.mjs` checks every preset, long labels and 80 random combinations of expanding and collapsing for overlapping boxes, connectors through boxes, diagonal lines and overflowing text.

Not tested: browsers other than Chromium, phones, screen readers, several people editing at once beyond conflict detection, and processes much larger than the sample.

### Defects found by testing and fixed

- Exported SVGs named hidden steps in hover text, so sharing a "Finance collapsed" picture would have revealed Finance's steps.
- Collapsing Finance before its ownership questions were answered moved *Check credit* to the Unassigned lane instead of hiding it.
- Hidden decisions left connectors labelled just "Yes" or "No". They now say what is handed over.
- The rule-based draft turned "We don't ship orders on credit hold" into a step. It is now recorded as a rule.

## Main decisions

- **One model, many views.** Views are calculated from the model and settings. View settings are saved in a separate file and cannot change the model.
- **Python decides, JavaScript draws.** All hiding, merging and labelling is done in `project_view`. The browser gets a typed `ViewGraph`. Any frontend can replace the current one.
- **Collapsed lanes keep separate blocks.** A team that acts at two points gets two blocks on one tray, so its connections do not appear to loop.
- **A subprocess shared between teams stays visible** if its lead lane is collapsed and another named team takes part. Otherwise collapsing Sales would hide Warehouse work.
- **AI proposes; code decides.** Quotes must appear in the source. Only a person's answer makes something *confirmed*. Changes that contradict confirmed or hand-edited items become issues, not overwrites.
- **Hand edits are atomic** and can be undone. Saving over a newer revision is refused.
- **Files, not a database.** One folder per process.

## Limitations

- The cross-functional map is wide. At *Fit* on a laptop its text is small: zoom, collapse lanes, open a subprocess, or use an exported image.
- Boxes are placed automatically and cannot be dragged.
- The rule-based draft handles simple sentences. It is a starting point, not a substitute for AI extraction.
- Import is text only (`.txt`, `.md` or paste) and JSON project files. Word and PDF are not read.
- There is no login or user separation. The app listens on 127.0.0.1 by default.
- The page's security policy allows `unsafe-eval`, which the connector-routing library needs. Scripts can still load only from the app itself, and user text is always inserted as text.
- Gradio's version range was tested only with the version current at the time of the build.

## Before relying on it with AI

1. Set a credential and run three or four of your own fictional or approved descriptions.
2. Check the quotes and the *inferred* markers against the text.
3. Confirm that the default model's 30-day data retention is acceptable, or set `WORKFRIEND_MODEL`. Note that a declined request may be retried on a fallback model.

## Screenshots

| | |
|---|---|
| [Clarify](screenshots/1-clarify.png) | [Provisional map](screenshots/2-provisional-map.png) |
| [Executive](screenshots/3-executive.png) | [Cross-functional](screenshots/4-operational.png), [exported](screenshots/4b-operational-exported.png) |
| [Detailed: Pick and pack](screenshots/5-detailed-pick-and-pack.png) | [Sales and Finance collapsed](screenshots/6-sales-and-finance-collapsed.png), [exported](screenshots/7-exported-collapsed.png) |
| [Register](screenshots/8-register.png) | [Inside Gradio](screenshots/9-inside-gradio.png) |
