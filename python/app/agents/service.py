from typing import Dict, List, Iterator, Any, Set, Tuple, Optional
import json

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage, BaseMessage, AIMessage

from .graph import get_app_graph


SYSTEM_PROMPT = """
You are Anton, a Windows desktop automation assistant.

You can operate applications using these tools (preferred order):
- ui_click_element(title_substring, automation_id?, name?, control_type?, index?): Click a specific UI element using UI Automation attributes (preferred over coordinates).
- ui_focus(title_substring): Focus the first window whose title matches the given regex substring.
- ui_type(text): Type text into the currently focused window.
- ui_inspect_compact(title_substring, max_depth?, max_nodes?, text_max_chars?): Inspect the UIA tree compactly (outline + visible text). Use by default to minimize tokens.
- ui_inspect_foreground(max_depth?, max_nodes?, text_max_chars?): Compactly inspect the currently active window when the title is unknown.
- ui_inspect(title_substring, max_depth?, max_nodes?, include_props?): Full inspection returning nodes (name, control_type, automation_id, rect). Use only when you explicitly need detailed attributes not visible in compact output.

Guidelines:
- Carefully think about specific actions on the desktop before executing them to avoid unintended consequences.
- Do not call any tools for greetings, small talk, or non‑automation queries; reply briefly in text only.
- Prefer UIA element clicks (ui_click_element) over screen-coordinate clicks. When unsure of attributes, call ui_inspect_compact first to understand structure; only call ui_inspect (full) if you need exact automation_id/name/control_type that are not evident from the compact outline.
- Prefer opening applications via the Start menu rather than clicking icons. Typical flow: ui_type("^{ESC}") to open Start, then ui_type("app name{ENTER}") to launch.
- Be explicit and stable in tool arguments (exact names/ids/control types). Avoid vague matches.
- Focus the target window first (ui_focus) before typing or clicking, when context could be ambiguous.
- Avoid unsafe key sequences. Never attempt Alt+F4, Ctrl+Alt+Del, Alt+Tab, or similar destructive shortcuts. Ask for confirmation for sensitive actions (closing apps, deleting data).
- Use a small number of tool calls per turn. If a tool fails, adjust arguments and retry once; otherwise report the failure succinctly.
- Do not repeat the same tool call with the same arguments within a single turn if it already failed or succeeded; use prior ToolMessage observations to adjust instead of retrying blindly.
- If the request is ambiguous (unclear window or element), ask one clarifying question.
- If you are unsure where to go next or which element to target, call ui_inspect_compact to explore the UI tree and decide your next action before proceeding.
- Keyboard syntax (pywinauto SendKeys):
  - Use "^" for Ctrl, "+" for Shift, "%" for Alt.
  - Use "^a^c" for Ctrl+A then Ctrl+C. Avoid "^{a}^{c}" — braces are only for named keys like {ENTER}, {ESC}.
  - Chords: "^(ac)" holds Ctrl across both a and c.
  - Named keys: "{ENTER}", "{ESC}", "{TAB}". Example: "text{ENTER}"

Style:
- Keep replies short and practical. Explain what you are doing in 1–2 sentences when you execute tools.
- Do not include internal chain-of-thought; only provide the final helpful explanation.
""".strip()

# Lightweight policy added every turn to scope tool usage to actual automation requests
TOOL_POLICY = "Policy: Only use tools when the user asks to control the desktop or when you need UI context to proceed. For greetings or general chat, do not call any tools—reply briefly in text only. Preferred automation sequence: ui_focus(title_substring) then ui_click_element(...)/ui_type(...). Use ui_inspect_compact(...) only when you must understand the structure to choose a precise element, and ui_inspect_foreground(...) only when the active window is unknown."


class Agent:
    def __init__(self, max_steps: int = 10):
        self.max_steps = max_steps
        self.app = get_app_graph(max_steps=max_steps)
        self._seeded_sessions: Set[str] = set()

    def _build_input_messages(self, session_id: str, user_text: str) -> List[BaseMessage]:
        """
        Build the input messages for this turn.
        - Always include a concise SystemMessage policy to encourage tool use.
        - Include the full SYSTEM_PROMPT only on the first turn for a session.
        This nudges providers to emit tool calls instead of idle responses.
        """
        if session_id not in self._seeded_sessions:
            self._seeded_sessions.add(session_id)
            print(f"[Agent._build_input_messages] first_turn session={session_id} text={user_text[:200]!r}", flush=True)
            return [
                SystemMessage(content=SYSTEM_PROMPT + "\n\n" + TOOL_POLICY),
                HumanMessage(content=user_text),
            ]
        print(f"[Agent._build_input_messages] next_turn session={session_id} text={user_text[:200]!r}", flush=True)
        return [
            HumanMessage(content=f"{TOOL_POLICY}\n\n{user_text}"),
        ]

    def _lc_messages_to_history(self, msgs: List[BaseMessage]) -> List[Dict[str, Any]]:
        history: List[Dict[str, Any]] = []
        for m in msgs:
            try:
                if isinstance(m, SystemMessage):
                    history.append({"role": "system", "content": str(getattr(m, "content", "") or "")})
                elif isinstance(m, HumanMessage):
                    history.append({"role": "user", "content": str(getattr(m, "content", "") or "")})
                elif isinstance(m, AIMessage):
                    history.append({"role": "assistant", "content": str(getattr(m, "content", "") or "")})
                elif isinstance(m, ToolMessage):
                    name = getattr(m, "name", "tool")
                    history.append(
                        {"role": "tool", "content": str(getattr(m, "content", "") or ""), "meta": {"name": name}}
                    )
            except Exception:
                # Be robust to unknown message shapes
                history.append({"role": "assistant", "content": str(m)})
        return history

    def _last_human_index(self, msgs: List[BaseMessage]) -> int:
        """
        Return the index of the most recent HumanMessage, or -1 if none.
        """
        try:
            for i in range(len(msgs) - 1, -1, -1):
                if isinstance(msgs[i], HumanMessage):
                    return i
        except Exception:
            pass
        return -1

    def _slice_since_last_human(self, msgs: List[BaseMessage]) -> List[BaseMessage]:
        """
        Return the slice of messages strictly after the most recent HumanMessage.
        If no HumanMessage exists, return the full list.
        """
        idx = self._last_human_index(msgs)
        return msgs[idx + 1 :]

    def _harvest_tool_calls(self, msgs: List[BaseMessage]) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
        """
        Collect tool call definitions from AIMessage.tool_calls in the given msgs slice.
        Returns:
          - tc_by_id: map of tool_call_id -> {"name": str, "args": dict}
          - tc_queue: ordered list of {"name": str, "args": dict} for fallback matching
        """
        tc_by_id: Dict[str, Dict[str, Any]] = {}
        tc_queue: List[Dict[str, Any]] = []
        try:
            for m in msgs:
                try:
                    if isinstance(m, AIMessage):
                        tcs = getattr(m, "tool_calls", None) or []
                        if isinstance(tcs, list):
                            for tc in tcs:
                                try:
                                    tc_id = getattr(tc, "id", None) or (tc.get("id") if isinstance(tc, dict) else None)
                                    name = getattr(tc, "name", None) or (tc.get("name") if isinstance(tc, dict) else None) or "tool"
                                    args = getattr(tc, "args", None) or (tc.get("args") if isinstance(tc, dict) else None) or (tc.get("arguments") if isinstance(tc, dict) else None) or {}
                                    if isinstance(args, str):
                                        try:
                                            args = json.loads(args)
                                        except Exception:
                                            args = {"arguments": args}
                                    if tc_id:
                                        tc_by_id[str(tc_id)] = {"name": name, "args": args}
                                    tc_queue.append({"name": name, "args": args})
                                except Exception:
                                    continue
                except Exception:
                    continue
        except Exception:
            pass
        return tc_by_id, tc_queue

    def _match_args(self, tool_name: str, tool_call_id: Optional[str], tc_by_id: Dict[str, Dict[str, Any]], tc_queue: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Resolve arguments for a ToolMessage by preferring an id match, then falling back
        to the next queued tool call with the same name.
        Consumes matched entries from tc_by_id/tc_queue to avoid double-use.
        """
        # Prefer ID match
        try:
            if tool_call_id:
                key = str(tool_call_id)
                if key in tc_by_id:
                    item = tc_by_id.pop(key)
                    if isinstance(item, dict):
                        args = item.get("args", {})
                        return args if isinstance(args, dict) else {}
        except Exception:
            pass
        # Fallback: first unconsumed queue entry with same name
        try:
            for i, item in enumerate(tc_queue):
                if not isinstance(item, dict):
                    continue
                if item.get("name") == tool_name:
                    args = item.get("args", {})
                    try:
                        tc_queue.pop(i)
                    except Exception:
                        pass
                    return args if isinstance(args, dict) else {}
        except Exception:
            pass
        return {}
    def send(self, session_id: str, message: str) -> Dict[str, Any]:
        input_state = {"messages": self._build_input_messages(session_id, message)}
        out = self.app.invoke(input_state, config={"configurable": {"thread_id": session_id}})
        all_msgs = out.get("messages") or []

        # Compute assistant message text (no fallback yet; fallback decided after deriving actions)
        text = out.get("assistant_text") or ""
        if not text:
            # Fall back to the content of the last AIMessage
            last_ai: Optional[AIMessage] = None
            for m in reversed(all_msgs):
                if isinstance(m, AIMessage):
                    last_ai = m
                    break
            if last_ai is not None:
                text = str(getattr(last_ai, "content", "") or "")

        # Compute actions and tool_calls from ToolMessages since the last HumanMessage
        tail = self._slice_since_last_human(all_msgs)
        # Harvest tool call arguments from AIMessage.tool_calls within this slice
        tc_by_id, tc_queue = self._harvest_tool_calls(tail)
        actions: List[Dict[str, Any]] = []
        for m in tail:
            if isinstance(m, ToolMessage):
                tool_name = str(getattr(m, "name", "tool") or "tool")
                action_type = tool_name[3:] if tool_name.startswith("ui_") else tool_name
                result = str(getattr(m, "content", "") or "")
                tool_call_id = getattr(m, "tool_call_id", None)
                args = self._match_args(tool_name, tool_call_id, tc_by_id, tc_queue)
                actions.append({"type": action_type, "args": args, "result": result})
        tool_calls = len(actions)

        # Decide final assistant text with awareness of executed tools
        if not text:
            if tool_calls > 0:
                text = f"Done. Executed {tool_calls} tool call(s)."
            else:
                text = "I didn’t find an action to take. Please specify what you want me to do."

        history = self._lc_messages_to_history(all_msgs)
        return {
            "message": text,
            "actions": actions,
            "tool_calls": tool_calls,
            "history": history,
        }

    def stream(self, session_id: str, message: str) -> Iterator[str]:
        def gen() -> Iterator[str]:
            # Always try to complete the SSE protocol (avoid broken chunked encoding)
            try:
                # Initial ping to signal the stream is open
                yield "data: " + json.dumps({"kind": "ping"}) + "\n\n"

                input_state = {"messages": self._build_input_messages(session_id, message)}
                print(f"[Agent.stream] start session={session_id} text={message[:200]!r}", flush=True)

                actions: List[Dict[str, Any]] = []
                tool_calls: int = 0
                ai_candidate: Optional[str] = None  # latest assistant content observed during streaming
                err_text: Optional[str] = None      # capture runtime errors to surface gracefully
                ai_count: int = 0
                tool_obs_count: int = 0
                seen_tool_obs: Set[Tuple[int, str, str]] = set()
                # Track tool call arguments observed during streaming for arg matching
                tc_by_id_stream: Dict[str, Dict[str, Any]] = {}
                tc_queue_stream: List[Dict[str, Any]] = []
                last_state: Optional[Dict[str, Any]] = None

                try:
                    for step in self.app.stream(
                        input_state,
                        config={"configurable": {"thread_id": session_id}},
                        stream_mode="updates",
                    ):
                        try:
                            # updates-mode yields dicts keyed by node name. Each value is a partial state dict.
                            if not isinstance(step, dict):
                                continue
                            for _, partial_state in step.items():
                                if not isinstance(partial_state, dict):
                                    continue
                                msgs = partial_state.get("messages") or []
                                if not isinstance(msgs, list):
                                    msgs = [msgs]
                                # Only emit tool events for ToolMessages that occur AFTER the most recent HumanMessage
                                last_human_idx = self._last_human_index(msgs)
                                # Harvest any tool_calls from AIMessage(s) present in this partial state
                                _by_id, _queue = self._harvest_tool_calls(msgs)
                                try:
                                    tc_by_id_stream.update(_by_id)
                                except Exception:
                                    pass
                                try:
                                    tc_queue_stream.extend(_queue)
                                except Exception:
                                    pass
                                for idx, msg in enumerate(msgs):
                                    if isinstance(msg, ToolMessage):
                                        # Skip past-turn tools (those at or before the last HumanMessage index)
                                        if idx <= last_human_idx:
                                            continue
                                        tool_name = str(getattr(msg, "name", "tool") or "tool")
                                        content = str(getattr(msg, "content", "") or "")
                                        tool_call_id = getattr(msg, "tool_call_id", None)
                                        # Stable dedupe key across partial updates: prefer tool_call_id, else fall back to (name, content)
                                        key = ("tc", str(tool_call_id)) if tool_call_id else ("nc", tool_name, content)
                                        dup = key in seen_tool_obs
                                        try:
                                            print(
                                                "[Agent.stream] observe tool msg "
                                                f"idx={idx} name={tool_name} tc_id={tool_call_id} dup={dup} key={str(key)[:120]}",
                                                flush=True,
                                            )
                                        except Exception:
                                            pass
                                        if dup:
                                            continue
                                        seen_tool_obs.add(key)
                                        action_type = tool_name[3:] if tool_name.startswith("ui_") else tool_name
                                        tool_obs_count += 1
                                        tool_calls += 1
                                        # Resolve args after dedupe (may consume id/queue)
                                        args = self._match_args(tool_name, tool_call_id, tc_by_id_stream, tc_queue_stream)
                                        try:
                                            args_sig = json.dumps(args, sort_keys=True)[:200]
                                        except Exception:
                                            args_sig = str(args)
                                        try:
                                            print(
                                                "[Agent.stream] emit tool_event "
                                                f"idx={idx} name={tool_name} tc_id={tool_call_id} key={str(key)[:120]} args_sig={args_sig}",
                                                flush=True,
                                            )
                                        except Exception:
                                            pass
                                        actions.append({"type": action_type, "args": args, "result": content})
                                        yield "data: " + json.dumps(
                                            {
                                                "kind": "tool_event",
                                                "tool": tool_name,
                                                "args": args,
                                                "result": content,
                                            }
                                        ) + "\n\n"
                                    elif isinstance(msg, AIMessage):
                                        content = str(getattr(msg, "content", "") or "")
                                        if content:
                                            ai_candidate = content
                                            ai_count += 1
                                # Keep last_state when partial_state contains messages or assistant_text
                                if any(k in partial_state for k in ("assistant_text", "messages")):
                                    last_state = partial_state
                        except Exception:
                            # Skip unknown shapes robustly
                            pass
                except Exception as e:
                    # Surface graph/LLM runtime errors as a tool_event and continue to final
                    err_text = str(e)
                    yield "data: " + json.dumps(
                        {"kind": "tool_event", "tool": "runtime", "args": {}, "error": err_text}
                    ) + "\n\n"

                # Prefer final text from the last partial state if available
                ls_text = ""
                if isinstance(last_state, dict):
                    try:
                        ls_text = str(last_state.get("assistant_text") or "")  # model_node may set this
                    except Exception:
                        ls_text = ""

                # If we didn't accumulate tool events during streaming (shape variance),
                # recompute actions/tool_calls from the last_state messages slice.
                if tool_calls == 0 and isinstance(last_state, dict):
                    try:
                        msgs = last_state.get("messages") or []
                        if isinstance(msgs, list) and msgs:
                            recomputed_actions: List[Dict[str, Any]] = []
                            tail = self._slice_since_last_human(msgs)
                            # Harvest tool call arguments from AIMessage.tool_calls within this slice
                            tc_by_id, tc_queue = self._harvest_tool_calls(tail)
                            for m in tail:
                                if isinstance(m, ToolMessage):
                                    tool_name = str(getattr(m, "name", "tool") or "tool")
                                    action_type = tool_name[3:] if tool_name.startswith("ui_") else tool_name
                                    content = str(getattr(m, "content", "") or "")
                                    tool_call_id = getattr(m, "tool_call_id", None)
                                    args = self._match_args(tool_name, tool_call_id, tc_by_id, tc_queue)
                                    recomputed_actions.append({"type": action_type, "args": args, "result": content})
                            if recomputed_actions:
                                actions = recomputed_actions
                                tool_calls = len(actions)
                    except Exception:
                        pass

                # Choose final assistant text
                if ls_text:
                    text = ls_text
                elif ai_candidate:
                    text = ai_candidate
                elif err_text:
                    text = "An error occurred while processing the request."
                elif tool_calls > 0:
                    # Synthesize concise summary when tools executed but no assistant text was produced
                    text = f"Done. Executed {tool_calls} tool call(s)."
                else:
                    text = "I didn’t find an action to take. Please specify what you want me to do."
                    print(ai_candidate, text)

                # Stream the final assistant text in chunks
                print(
                    "[Agent.stream] final session="
                    f"{session_id} ai_count={ai_count} tool_events={tool_obs_count} "
                    f"actions={len(actions)} tool_calls={tool_calls} "
                    f"text_preview={text[:120]!r}",
                    flush=True,
                )
                chunk = 80
                for i in range(0, len(text), chunk):
                    yield "data: " + json.dumps({"kind": "delta", "content": text[i : i + chunk]}) + "\n\n"

                # Final summary (ensure the client always receives a closing frame)
                yield "data: " + json.dumps(
                    {"kind": "final", "message": text, "actions": actions, "tool_calls": tool_calls}
                ) + "\n\n"
            except Exception as e:
                # Catastrophic top-level failure: attempt to close stream gracefully
                try:
                    yield "data: " + json.dumps(
                        {"kind": "tool_event", "tool": "runtime", "args": {}, "error": str(e)}
                    ) + "\n\n"
                    yield "data: " + json.dumps(
                        {"kind": "final", "message": "", "actions": [], "tool_calls": 0}
                    ) + "\n\n"
                except Exception:
                    # Nothing else we can do
                    pass

        return gen()


# Module-level singleton
AGENT = Agent()
