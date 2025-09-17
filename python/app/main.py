from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from .automation import click_at, type_text, focus_by_title
from .agent import run_agent

app = FastAPI()

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins
    allow_credentials=True,
    allow_methods=["*"],  # Allows all methods
    allow_headers=["*"],  # Allows all headers
)

class ClickBody(BaseModel):
    x: int
    y: int

class TypeBody(BaseModel):
    text: str

class FocusBody(BaseModel):
    title: str

class AgentBody(BaseModel):
    message: str

@app.get("/health")
def health():
    return {"ok": True}

@app.post("/ui/click")
def ui_click(body: ClickBody):
    return {"ok": click_at(body.x, body.y)}

@app.post("/ui/type")
def ui_type(body: TypeBody):
    return {"ok": type_text(body.text)}

@app.post("/ui/focus")
def ui_focus(body: FocusBody):
    return {"ok": focus_by_title(body.title)}

@app.post("/agent/run")
def agent_run(body: AgentBody):
    return run_agent(body.message)