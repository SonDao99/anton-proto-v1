import json
from typing import Dict, Any, List, Optional, TypedDict, Annotated

from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage, BaseMessage
from langgraph.graph.message import add_messages
from langgraph.checkpoint.memory import MemorySaver

from .models import get_default_model_spec, make_llm
from .tools import TOOLS


# === LangGraph Plan–Act–Observe implementation ===

# Module-level checkpointer and graph cache
_CHECKPOINTER = MemorySaver()
_APP_BY_STEPS: Dict[int, Any] = {}


class AgentState(TypedDict, total=False):
    messages: Annotated[List[BaseMessage], add_messages]
    assistant_text: Optional[str]



def _content_to_str_any(msg: Any) -> str:
    """
    Extract text from a LangChain BaseMessage in a simple, provider-agnostic way.
    Prefers the standard .content field and handles list-of-parts with "text".
    """
    try:
        c = getattr(msg, "content", None)
        if c is None or c == "":
            return ""
        if isinstance(c, list):
            parts: List[str] = []
            for p in c:
                if isinstance(p, dict) and isinstance(p.get("text"), str):
                    parts.append(p["text"])
                else:
                    parts.append(str(p))
            return "".join(parts)
        if isinstance(c, str):
            return c
        return str(c)
    except Exception:
        try:
            v = getattr(msg, "content", "")
            return v if isinstance(v, str) else str(v)
        except Exception:
            return str(msg)


def model_node(state: AgentState) -> AgentState:
    model_spec = get_default_model_spec()
    llm = make_llm(model_spec)
    llm_with_tools = llm.bind_tools(TOOLS)

    # Invoke LLM with bound tools
    ai_response = llm_with_tools.invoke(state["messages"])
    ai_text = _content_to_str_any(ai_response)
    raw_tool_calls = getattr(ai_response, "tool_calls", None) or []

    # If the model requested tools but provided no narration text,
    # emit a brief assistant message BEFORE the provider AIMessage.
    # This allows the UI to show a response alongside tool events,
    # while keeping the provider AIMessage (with tool_calls) last for routing.
    try:
        if raw_tool_calls and not (isinstance(ai_text, str) and ai_text.strip()):
            state["messages"].append(AIMessage(content="Executing requested action(s)..."))
    except Exception:
        # Non-fatal; continue appending provider message
        pass

    # Always append the original provider message when available; do NOT synthesize a second assistant message
    try:
        if isinstance(ai_response, BaseMessage):
            state["messages"].append(ai_response)
        else:
            # Best-effort fallback for non-BaseMessage responses
            state["messages"].append(
                AIMessage(
                    content=ai_text,
                    tool_calls=raw_tool_calls if isinstance(raw_tool_calls, list) else [],
                )
            )
    except Exception:
        state["messages"].append(
            AIMessage(
                content=ai_text,
                tool_calls=raw_tool_calls if isinstance(raw_tool_calls, list) else [],
            )
        )

    # If no tool calls, decide assistant_text:
    # - Prefer actual ai_text if present
    # - Otherwise, if tools executed earlier in this turn (since last HumanMessage), synthesize a concise summary
    # - Otherwise leave unset (service layer may choose a generic fallback)
    def _has_tool_calls_msg(msg: Any) -> bool:
        try:
            tc = getattr(msg, "tool_calls", None)
            if tc:
                return True
            ak = getattr(msg, "additional_kwargs", None)
            if isinstance(ak, dict) and (ak.get("tool_calls") or ak.get("function_call")):
                return True
        except Exception:
            pass
        return False

    def _tool_msgs_since_last_human(messages: List[BaseMessage]) -> int:
        count = 0
        for m in reversed(messages or []):
            if isinstance(m, HumanMessage):
                break
            if isinstance(m, ToolMessage):
                count += 1
        return count

    has_calls = _has_tool_calls_msg(ai_response)
    if not has_calls:
        if ai_text and str(ai_text).strip():
            state["assistant_text"] = ai_text
        else:
            n = _tool_msgs_since_last_human(state.get("messages", []))
            if n > 0:
                state["assistant_text"] = f"Done. Executed {n} tool call(s)."
    return state


def build_langgraph(max_steps: int = 4):
    def router(state: AgentState) -> str:
        # Determine if the latest assistant turn requested tools
        last_ai: Optional[AIMessage] = None
        for m in reversed(state.get("messages", []) or []):
            if isinstance(m, AIMessage):
                last_ai = m
                break

        def _has_tool_calls(msg: BaseMessage) -> bool:
            try:
                tc = getattr(msg, "tool_calls", None)
                if tc:
                    return bool(tc)
                ak = getattr(msg, "additional_kwargs", None)
                if isinstance(ak, dict):
                    # Be tolerant to provider variants
                    if ak.get("tool_calls") or ak.get("function_call"):
                        return True
            except Exception:
                pass
            return False

        if last_ai is None or not _has_tool_calls(last_ai):
            return "end"

        # Count ToolMessage instances since the most recent HumanMessage
        count_since_human = 0
        for m in reversed(state.get("messages", []) or []):
            if isinstance(m, HumanMessage):
                break
            if isinstance(m, ToolMessage):
                count_since_human += 1

        return "tools" if count_since_human < max_steps else "end"

    g = StateGraph(AgentState)
    g.add_node("model", model_node)
    g.add_node("tools", ToolNode(TOOLS))
    g.set_entry_point("model")
    g.add_conditional_edges("model", router, {"tools": "tools", "end": END})
    g.add_edge("tools", "model")
    return g


# Graph accessor with persistent checkpointer
def get_app_graph(max_steps: int = 4):
    cached = _APP_BY_STEPS.get(max_steps)
    if cached is not None:
        return cached
    g = build_langgraph(max_steps=max_steps)
    app = g.compile(checkpointer=_CHECKPOINTER)
    _APP_BY_STEPS[max_steps] = app
    return app
