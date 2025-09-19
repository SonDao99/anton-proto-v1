from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Dict, List, Literal, Optional

from ..agents.service import AGENT


router = APIRouter()


# === Chat models ===
class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    meta: Optional[dict] = None


class ChatRequest(BaseModel):
    session_id: str
    message: str


class ChatResponse(BaseModel):
    message: str
    actions: list
    tool_calls: int
    history: List[ChatMessage]


@router.post("/chat", response_model=ChatResponse)
async def chat_endpoint(req: ChatRequest):
    """
    Single-turn chat endpoint backed by the compiled LangGraph agent service.
    Memory is handled by LangGraph's checkpointer keyed by session_id (thread_id).
    """
    out = AGENT.send(req.session_id, req.message)

    # Convert history (list of dicts) to pydantic ChatMessage for the client
    items = out.get("history") or []
    history: List[ChatMessage] = []
    for m in items:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        content = m.get("content", "")
        meta = m.get("meta")
        if role in ("system", "user", "assistant", "tool"):
            history.append(ChatMessage(role=role, content=content, meta=meta))

    return ChatResponse(
        message=out.get("message") or "",
        actions=out.get("actions") or [],
        tool_calls=out.get("tool_calls") or 0,
        history=history,
    )


@router.get("/chat/stream")
async def chat_stream(session_id: str, message: str):
    """
    SSE stream for a single chat turn.
    Frames:
      - {"kind": "ping"}
      - {"kind": "tool_event", "tool", "args", "result|error"}
      - {"kind": "delta", "content"}
      - {"kind": "final", "message", "actions", "tool_calls"}
    """
    try:
        print(f"[api.chat_stream] session_id={session_id} message={message[:200]!r}", flush=True)
    except Exception:
        pass
    return StreamingResponse(
        AGENT.stream(session_id, message),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "service": "agent",
        "endpoints": ["/agent/chat", "/agent/chat/stream"],
    }
