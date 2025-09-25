import json
from typing import Dict, Any, List, Optional, TypedDict, Annotated

from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage, BaseMessage, SystemMessage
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

def _compact_tool_content(name: str, content: str) -> str:
    """Compact large tool outputs to keep tokens small."""
    try:
        if name in ("ui_inspect", "ui_inspect_compact", "ui_inspect_foreground"):
            data = json.loads(content)
            title = data.get("window_title")
            outline = data.get("outline") or []
            count = data.get("count")
            header = f'[{name}] title="{title}"'
            if isinstance(count, int):
                header += f" count={count}"
            if isinstance(outline, list) and outline:
                lines = outline[:120]
                return header + "\n" + "\n".join(lines)
            text = data.get("text")
            if isinstance(text, str) and text:
                return header + "\n" + text[:600]
    except Exception:
        pass
    return (content or "")[:600]

def _summarize_messages_for_llm(messages: List[BaseMessage]) -> List[BaseMessage]:
    """
    Heuristically compress older conversation:
    - Keep the last K messages verbatim.
    - Summarize everything before that into a single SystemMessage.
    - Compact large ToolMessages (e.g., ui_inspect) regardless of position.
    """
    # Late import to avoid cyclic import at module import time
    try:
        from .core.config import settings  # type: ignore
    except Exception:
        # If settings unavailable, no summarization
        return messages

    try:
        if not getattr(settings, "history_summary_enabled", True):
            return messages

        keep = int(getattr(settings, "history_summary_keep_messages", 20) or 20)
        max_chars = int(getattr(settings, "history_summary_max_chars", 2000) or 2000)
        compact_inspect = bool(getattr(settings, "history_summary_inspect_compact", True))

        msgs = list(messages or [])
        n = len(msgs)
        if n <= keep:
            if compact_inspect:
                out: List[BaseMessage] = []
                for m in msgs:
                    if isinstance(m, ToolMessage):
                        name = getattr(m, "name", "tool") or "tool"
                        content = str(getattr(m, "content", "") or "")
                        if name in ("ui_inspect", "ui_inspect_compact", "ui_inspect_foreground") and content:
                            content = _compact_tool_content(name, content)
                            out.append(ToolMessage(content=content, name=name, tool_call_id=getattr(m, "tool_call_id", None)))
                        else:
                            out.append(m)
                    else:
                        out.append(m)
                return out
            return msgs

        tail = msgs[-keep:]
        prefix = msgs[:-keep]

        parts: List[str] = []
        for m in prefix:
            try:
                if isinstance(m, HumanMessage):
                    txt = _content_to_str_any(m).strip()
                    if txt:
                        parts.append(f"- user: {txt[:200]}")
                elif isinstance(m, AIMessage):
                    txt = _content_to_str_any(m).strip()
                    if txt:
                        parts.append(f"- assistant: {txt[:200]}")
                elif isinstance(m, ToolMessage):
                    name = getattr(m, "name", "tool") or "tool"
                    content = str(getattr(m, "content", "") or "")
                    if compact_inspect:
                        content = _compact_tool_content(name, content)
                    parts.append(f"- tool[{name}]: {content[:200]}")
                else:
                    txt = str(getattr(m, "content", "") or "")
                    if txt:
                        parts.append(f"- note: {txt[:200]}")
            except Exception:
                continue

        summary_text = "Summary of prior context:\n" + "\n".join(parts)
        if len(summary_text) > max_chars:
            summary_text = summary_text[: max(0, max_chars - 100)] + "\n...[truncated]"

        summarized_msgs: List[BaseMessage] = [SystemMessage(content=summary_text)]

        out_tail: List[BaseMessage] = []
        for m in tail:
            if isinstance(m, ToolMessage) and compact_inspect:
                name = getattr(m, "name", "tool") or "tool"
                content = str(getattr(m, "content", "") or "")
                if name in ("ui_inspect", "ui_inspect_compact", "ui_inspect_foreground") and content:
                    content = _compact_tool_content(name, content)
                    out_tail.append(ToolMessage(content=content, name=name, tool_call_id=getattr(m, "tool_call_id", None)))
                else:
                    out_tail.append(m)
            else:
                out_tail.append(m)

        summarized_msgs.extend(out_tail)
        return summarized_msgs
    except Exception:
        return messages


def model_node(state: AgentState) -> AgentState:
    # Summarize/compact history before invoking the LLM
    try:
        msgs = state.get("messages", [])
        state["messages"] = _summarize_messages_for_llm(msgs)
    except Exception:
        pass
    model_spec = get_default_model_spec()
    llm = make_llm(model_spec)
    llm_with_tools = llm.bind_tools(TOOLS)

    # Invoke LLM with bound tools
    ai_response = llm_with_tools.invoke(state["messages"])
    ai_text = _content_to_str_any(ai_response)
    raw_tool_calls = getattr(ai_response, "tool_calls", None) or []

    # If the user turn appears to be small talk (e.g., "hi"), do not execute any tools.
    # Strip provider-emitted tool calls (e.g., ui_inspect_foreground) and ensure a brief text reply.
    try:
        def _last_human_text(msgs):
            try:
                for m in reversed(msgs or []):
                    if isinstance(m, HumanMessage):
                        return _content_to_str_any(m)
            except Exception:
                pass
            return ""
        def _is_smalltalk(s: str) -> bool:
            t = (s or "").strip().lower()
            if not t:
                return False
            greetings = (
                "hi", "hello", "hey", "yo", "sup",
                "good morning", "good afternoon", "good evening",
                "thanks", "thank you"
            )
            if any(t == g or t.startswith(g + " ") or t.endswith(" " + g) or t == g + "!" for g in greetings):
                return True
            words = t.split()
            if len(words) <= 4 and not any(v in t for v in ("open", "click", "type", "focus", "launch", "start", "search", "go to", "navigate")):
                return True
            return False
        last_user = _last_human_text(state.get("messages", []))
        if _is_smalltalk(last_user):
            raw_tool_calls = []
            if not (isinstance(ai_text, str) and ai_text.strip()):
                ai_text = "Hello! How can I help you with your desktop?"
            ai_response = AIMessage(content=ai_text, tool_calls=[])
    except Exception:
        # Non-fatal: if classification fails, proceed normally
        pass

    # Debug: log tool call summary for this model step
    try:
        names = []
        for tc in (raw_tool_calls if isinstance(raw_tool_calls, list) else []):
            try:
                n = getattr(tc, "name", None)
                if n is None and isinstance(tc, dict):
                    n = tc.get("name")
                names.append(str(n))
            except Exception:
                continue
        print(
            "[graph.model_node] tool_calls="
            f"{len(raw_tool_calls) if isinstance(raw_tool_calls, list) else 0} "
            f"names={names} ai_text_present={bool(str(ai_text).strip())}",
            flush=True,
        )
    except Exception:
        pass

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
            try:
                print("[graph.router] last_ai_has_calls=False -> end", flush=True)
            except Exception:
                pass
            return "end"

        # Count ToolMessage instances since the most recent HumanMessage
        count_since_human = 0
        for m in reversed(state.get("messages", []) or []):
            if isinstance(m, HumanMessage):
                break
            if isinstance(m, ToolMessage):
                count_since_human += 1

        decision = "tools" if count_since_human < max_steps else "end"
        try:
            print(
                "[graph.router] last_ai_has_calls=True "
                f"count_since_human={count_since_human} max_steps={max_steps} -> {decision}",
                flush=True,
            )
        except Exception:
            pass
        return decision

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
