# WorkFriend Process Mapper

Paste a messy description of how work gets done. WorkFriend turns it into one process model, asks a few questions about what is missing, and gives you a map, a narrative and a register of open questions. All three are generated from that same model, so they agree.

You can show the process as three boxes for executives, as swimlanes for a workshop, or step by step for the people doing the work. You can expand one subprocess, or collapse one team to a black box, without losing how it connects to the rest.

![Cross-functional map with Sales and Finance collapsed and Pick and pack expanded](docs/screenshots/7-exported-collapsed.png)

## Run it

Python 3.11 or newer. No Node, build step, account or API key is needed.

```bash
pip install -e .
```

```bash
python -m workfriend
```

Open http://127.0.0.1:8765. Your processes are saved in `./workfriend-data`; use `--data` and `--port` to change that.

## Five-minute walkthrough

1. Choose **Use the sample**, then **Find the process**. The sample is a fictional wholesale food order. Its extraction was prepared in advance and is labelled so.
2. In **Clarify**, answer a question (suggested answers are provided), and defer another or mark it unknown. You can go to the map at any time; it stays marked *Provisional*.
3. In **Map**, switch between Executive, Cross-functional, Department and Detailed.
4. Press **+** on *Pick and pack* to expand it in place, or double-click it to open it on its own. The breadcrumb takes you back.
5. Press **−** on the Finance lane. Its steps disappear; its handovers stay. Press **+** to bring them back.
6. Select any step to see its source quote and to edit it. **Undo** is at the top.
7. **Export** gives the current view as PNG or SVG, the narrative as Markdown, and the whole model as JSON. **Present** hides everything but the map.

Zooming with the mouse wheel only changes size. It never changes what is shown.

## Three ways to read your text

| Method | What it is | Needs |
|---|---|---|
| Prepared sample | Fixed extraction of the sample text only, for demos and tests | Nothing |
| Rule-based draft | Simple sentence rules. Not AI, rough, and says so | Nothing |
| Claude | Full extraction and clarification | The `ai` extra and a credential |

If Claude is chosen and fails, you get an error and your model is left as it was. It never falls back to another method silently.

### Turning on Claude

```bash
pip install -e ".[ai]"
```

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

With `ant auth login`, also set `WORKFRIEND_USE_ANT_PROFILE=1`, so that the app uses your sign-in only when you ask it to. Credentials stay on the server and are never sent to the browser.

- Your source text and answers are sent to the Claude API, and each run is billed.
- The default model requires 30-day data retention. Set `WORKFRIEND_MODEL` to use another one.
- If the model declines a request, the API may retry it on a fallback model.

## Use it inside Gradio

```python
from fastapi import FastAPI
import gradio as gr
from workfriend.integrations.gradio import mount, frame

app = FastAPI()
service = mount(app, "/workfriend", "workfriend-data")

with gr.Blocks() as demo:
    gr.HTML(frame("<project id>"))      # the interactive map

app = gr.mount_gradio_app(app, demo, path="/")
```

It all runs in one Python process. `service` is the same object the web API uses, so callbacks can create projects, extract, answer questions and read the narrative directly. There is a complete example, including a text box that builds a map:

```bash
pip install -e ".[gradio]"
```

```bash
python examples/gradio_app.py
```

Behind a real hostname, pass `allowed_hosts` to `mount`, or set `WORKFRIEND_ALLOWED_HOSTS`. If Gradio is served from a different origin, pass `frame_ancestors` too.

**There is no login.** By default the app listens only on your own machine. Put it behind your own sign-in before sharing it.

## How it fits together

```
workfriend/
  domain/        the model, edits, evidence checks, validation     Python + Pydantic
  providers/     Claude, rule-based draft, prepared sample
  projection/    model + view settings -> ViewGraph
  outputs/       narrative and register
  service.py     the operations; api.py exposes them over HTTP
  integrations/  Gradio
  static/        layout, drawing, interaction                      plain JavaScript
```

The browser receives a `ViewGraph` (`projection/contract.py`): boxes, lanes and connections already worked out for the current view. It decides only where they go and how they look. To replace the frontend, draw a `ViewGraph` and send edits to the same API. The routes are in `api.py`.

## Tests

```bash
pip install -e ".[dev,ai]"
```

```bash
python -m pytest
```

The browser tests need Node and Playwright, for development only. They start their own server with an empty data folder.

```bash
npm install && npx playwright install chromium
```

```bash
npm run e2e
```

```bash
SCALE=2 node tests/e2e/screenshots.mjs
```

The last command regenerates `docs/screenshots`.

See [the implementation report](docs/IMPLEMENTATION_REPORT.md) for results, decisions and limitations, and [third-party notices](THIRD_PARTY_NOTICES.md). The sample and its prepared answers are in `workfriend/fixtures/wholesale`.
