"""Process mapper inside Gradio, in one Python process. Needs: pip install gradio

    python examples/gradio_app.py      then open http://127.0.0.1:7860
"""
import os

import gradio as gr
import uvicorn
from fastapi import FastAPI

from workfriend.domain.models import DomainError
from workfriend.integrations.gradio import frame, mount
from workfriend.outputs.documents import narrative_markdown
from workfriend.providers import ProviderError
from workfriend.providers.fixture import sample_text

app = FastAPI()
service = mount(app, "/workfriend", os.environ.get("WORKFRIEND_DATA", "workfriend-data"))


def build(text: str):
    try:
        project = service.create("From Gradio", text)
        method = "fixture" if text.strip() == sample_text() else "rules"
        project, _ = service.extract(project.id, method, project.revision)
    except (DomainError, ProviderError) as exc:
        raise gr.Error(str(exc))
    return project.id, frame(project.id), narrative_markdown(project)


def refresh(project_id: str):
    return narrative_markdown(service.store.load(project_id)) if project_id else ""


with gr.Blocks(title="WorkFriend") as demo:
    pid = gr.State("")
    source = gr.Textbox(label="Describe the process", lines=5, value=sample_text())
    go = gr.Button("Map it", variant="primary")
    view = gr.HTML()
    with gr.Accordion("Narrative", open=False):
        text = gr.Markdown()
        again = gr.Button("Refresh after editing the map")
    go.click(build, source, [pid, view, text])
    again.click(refresh, pid, text)

app = gr.mount_gradio_app(app, demo, path="/")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", 7860)), log_level="warning")
