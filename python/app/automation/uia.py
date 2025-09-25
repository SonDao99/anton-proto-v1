from pywinauto import mouse, keyboard
from pywinauto import Desktop, Application
from ..core.config import settings
import re
import time

# Condition-based wait: idle CPU after UI actions
def _wait_for_idle_if_enabled() -> bool:
    """
    If enabled via settings, wait until the active window's process CPU usage settles after a UI action.
    Uses pywinauto's Application.wait_cpu_usage_lower (process CPU) as a proxy for UI idle.
    Returns True if wait ran, False otherwise (disabled or failed).
    """
    try:
        if getattr(settings, "wait_for_idle_after_actions", False):
            threshold = max(1, int(getattr(settings, "idle_cpu_threshold", 7) or 7))
            timeout = float(getattr(settings, "idle_wait_timeout", 5.0) or 5.0)

            # Determine the foreground process id
            pid = None
            try:
                import win32gui, win32process  # lazy import to avoid hard dependency for non-Windows paths
                hwnd = win32gui.GetForegroundWindow()
                if hwnd:
                    _, pid = win32process.GetWindowThreadProcessId(hwnd)
                    pid = int(pid)
            except Exception:
                pid = None

            if pid:
                try:
                    app = Application(backend="uia")
                    app.connect(process=pid)
                    try:
                        # Prefer keyword args when available
                        app.wait_cpu_usage_lower(threshold=threshold, timeout=timeout)
                    except TypeError:
                        # Fallback for older pywinauto signatures
                        app.wait_cpu_usage_lower(threshold, timeout)
                    return True
                except Exception:
                    # Swallow and fall back to a tiny sleep
                    time.sleep(min(timeout, 0.25))
                    return False
            else:
                # If PID is unavailable, avoid tight loop
                time.sleep(min(timeout, 0.25))
                return False
    except Exception as e:
        try:
            print(f"wait_for_idle_after_actions failed: {e}")
        except Exception:
            pass
    return False
def _get_foreground_pid():
    """Best-effort retrieval of the foreground window's process id."""
    try:
        import win32gui, win32process
        hwnd = win32gui.GetForegroundWindow()
        if hwnd:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            return int(pid)
    except Exception:
        pass
    return None

def _compile_title_pattern(q: str, allow_regex: bool = True, contains: bool = True, ignore_case: bool = True):
    flags = re.IGNORECASE if ignore_case else 0
    try:
        if allow_regex and isinstance(q, str) and len(q) >= 2 and q.startswith("/") and q.endswith("/"):
            inner = q[1:-1]
            return re.compile(inner, flags)
    except Exception:
        pass
    s = re.escape(q or "")
    return re.compile(f".*{s}.*" if contains else s, flags)

def _screen_size():
    """Return (width, height) for the primary monitor."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    except Exception:
        # Fallback to a generous default if API is unavailable
        return 10000, 10000


def click_at(x: int, y: int) -> bool:
    """Click at absolute screen coordinates (x,y) in pixels with bounds validation."""
    try:
        W, H = _screen_size()
        if not (0 <= x <= W and 0 <= y <= H):
            print(f"Click rejected: ({x},{y}) outside screen bounds ({W}x{H})")
            return False
        mouse.click(button="left", coords=(x, y))
        _wait_for_idle_if_enabled()
        return True
    except Exception as e:
        print(f"Click failed at ({x}, {y}): {e}")
        return False


def type_text(text: str) -> bool:
    """Type the exact text into the currently focused window, with safe-mode filtering and input normalization."""
    try:
        if getattr(settings, "safe_mode", False):
            # pywinauto key syntax examples: %{F4} = Alt+F4, ^%{DEL} ~ Ctrl+Alt+Del (symbolic), %{TAB} = Alt+Tab
            dangerous = ["%{F4}", "^%{DEL}", "%{TAB}"]
            for seq in dangerous:
                if seq in text:
                    print(f"Blocked dangerous sequence in safe_mode: {seq}")
                    return False
        # Normalize common brace misuse for letter shortcuts, e.g. '^{a}' -> '^a', '+{c}' -> '+c', '%{v}' -> '%v'
        try:
            norm = re.sub(r'([\^%+])\{([A-Za-z])\}', r'\1\2', text)
        except Exception:
            norm = text

        # Optional pause between key events for flaky targets
        try:
            pause = float(getattr(settings, "send_keys_pause", 0.0) or 0.0)
        except Exception:
            pause = 0.0

        # If the sequence ends with ENTER, send text first then ENTER after a short guard pause
        try:
            m_enter = re.search(r"(.*?)(\{ENTER(?:\s+\d+)?\}\s*|~\s*)$", norm, flags=re.IGNORECASE)
        except Exception:
            m_enter = None

        if m_enter:
            prefix = m_enter.group(1)
            enter_part = m_enter.group(2).strip()
            # Send prefix part (if any)
            if prefix:
                try:
                    keyboard.send_keys(prefix, with_spaces=True, pause=pause)
                except TypeError:
                    # Fallback for older pywinauto without 'pause' parameter
                    keyboard.send_keys(prefix, with_spaces=True)
                # Guard pause to let the target update text before ENTER
                try:
                    time.sleep(max(pause, 0.12))
                except Exception:
                    pass
            # Send the ENTER part (supports "~" alias or "{ENTER [N]}")
            try:
                keyboard.send_keys(enter_part, with_spaces=True, pause=pause)
            except TypeError:
                keyboard.send_keys(enter_part, with_spaces=True)
        else:
            try:
                keyboard.send_keys(norm, with_spaces=True, pause=pause)
            except TypeError:
                # Fallback for older pywinauto without 'pause' parameter
                keyboard.send_keys(norm, with_spaces=True)

        _wait_for_idle_if_enabled()
        return True
    except Exception as e:
        print(f"Type failed for text '{text}': {e}")
        return False


def focus_by_title(title_substring: str) -> bool:
    """Focus the first top-level window whose title contains the given substring (case-insensitive by default)."""
    try:
        # Compile a tolerant title pattern (supports /regex/ opt-in)
        pattern = _compile_title_pattern(
            title_substring, allow_regex=True, contains=True, ignore_case=True
        )

        desktop = Desktop(backend="uia")

        # Prefer enumerating top-levels to catch non-Window surfaces (e.g., Pane)
        candidates = []
        try:
            for w in desktop.windows():
                try:
                    if pattern.search(w.window_text() or ""):
                        candidates.append(w)
                except Exception:
                    continue
        except Exception:
            pass

        if candidates:
            # candidates are UIAWrapper objects (already exist, no wait needed)
            wrapper = candidates[0]
        else:
            # Fall back to WindowSpecification
            win = desktop.window(title_re=pattern, found_index=0)
            win.wait("exists enabled visible", timeout=settings.ui_timeout)
            wrapper = win.wrapper_object()

        # If minimized, restore first
        try:
            if hasattr(wrapper, "is_minimized") and wrapper.is_minimized():
                wrapper.restore()
                time.sleep(0.15)
        except Exception:
            pass

        # Primary focus attempt via wrapper (UIA SetFocus)
        try:
            wrapper.set_focus()
            _wait_for_idle_if_enabled()
            return True
        except Exception:
            pass

        # Fallback to spec-level focus (if win is available)
        if 'win' in locals():
            try:
                win.set_focus()
                _wait_for_idle_if_enabled()
                return True
            except Exception:
                pass

        # Last resort: click near title bar to bring window to foreground
        try:
            r = wrapper.rectangle()
            cx = min(int(r.left) + 60, int(r.right) - 10)
            cy = int(r.top) + 10
            if click_at(cx, cy):
                time.sleep(0.2)
                _wait_for_idle_if_enabled()
                return True
        except Exception:
            pass

        return False
    except Exception as e:
        print(f"Focus failed for title '{title_substring}': {e}")
        return False


def click_element(
    title_substring: str,
    automation_id: str | None = None,
    name: str | None = None,
    control_type: str | None = None,
    index: int = 0,
) -> bool:
    """
    Click a UI Automation element by attributes within a window.
    Matching is case-insensitive, and you can specify one or more of:
      - automation_id
      - name
      - control_type
    If multiple elements match, 'index' selects which occurrence (default 0).
    """
    try:
        if not any([automation_id, name, control_type]):
            print(
                "click_element: at least one of automation_id/name/control_type must be provided"
            )
            return False

        desktop = Desktop(backend="uia")
        pattern = _compile_title_pattern(
            title_substring, allow_regex=True, contains=True, ignore_case=True
        )
        win = desktop.window(title_re=pattern, found_index=0)
        if not win.exists(timeout=settings.ui_timeout):
            print(
                f"click_element: window not found for title '{title_substring}'"
            )
            return False

        root = win.wrapper_object()

        # Normalize matchers
        aid = (automation_id or "").strip().lower() or None
        nm = (name or "").strip().lower() or None
        ct = (control_type or "").strip().lower() or None

        def matches(ctrl) -> bool:
            try:
                info = ctrl.element_info
                if aid and (getattr(info, "automation_id", None) or "").lower() != aid:
                    return False
                if nm and (getattr(info, "name", None) or "").lower() != nm:
                    return False
                if ct and (getattr(info, "control_type", None) or "").lower() != ct:
                    return False
                return True
            except Exception:
                return False

        # BFS traversal to find all matches
        queue = [root]
        hits = []
        while queue:
            cur = queue.pop(0)
            if matches(cur):
                hits.append(cur)
            try:
                for child in cur.children():
                    queue.append(child)
            except Exception:
                pass

        if not hits:
            print("click_element: no matching element found")
            return False

        pick = hits[index] if 0 <= index < len(hits) else hits[-1]
        try:
            # Prefer a UIA-level click if available
            if hasattr(pick, "click_input"):
                pick.click_input()
                _wait_for_idle_if_enabled()
                return True
            # Fallback to clicking by rectangle center
            r = pick.rectangle()
            cx = int((r.left + r.right) / 2)
            cy = int((r.top + r.bottom) / 2)
            ok = click_at(cx, cy)
            if ok:
                _wait_for_idle_if_enabled()
            return ok
        except Exception as e:
            print(f"click_element: click failed - {e}")
            return False
    except Exception as e:
        print(f"click_element: unexpected error - {e}")
        return False


def inspect_window(title_substring: str, max_depth: int = None, max_nodes: int = None):
    """Inspect UI Automation tree for the first window whose title matches the tolerant pattern."""
    try:
        desktop = Desktop(backend="uia")
        pattern = _compile_title_pattern(
            title_substring, allow_regex=True, contains=True, ignore_case=True
        )
        win = desktop.window(title_re=pattern, found_index=0)
        win.wait("exists enabled visible", timeout=settings.ui_timeout)

        max_depth = max_depth or settings.max_ui_depth
        max_nodes = max_nodes or settings.max_ui_nodes

        root = win.wrapper_object()

        # Breadth-first traversal with depth and node caps
        queue = [(root, 0, None)]
        nodes = []
        next_id = 0

        def to_record(ctrl):
            r = ctrl.rectangle()
            info = ctrl.element_info
            return {
                "name": getattr(info, "name", None),
                "control_type": getattr(info, "control_type", None),
                "automation_id": getattr(info, "automation_id", None),
                "rect": [r.left, r.top, r.right, r.bottom],
            }

        while queue and len(nodes) < max_nodes:
            ctrl, depth, parent_id = queue.pop(0)
            try:
                data = to_record(ctrl)
            except Exception:
                data = {}
            node_id = next_id
            next_id += 1
            nodes.append({"id": node_id, "parent_id": parent_id, **data})

            if depth < max_depth:
                try:
                    for child in ctrl.children():
                        queue.append((child, depth + 1, node_id))
                except Exception:
                    pass

        return {"window_title": win.window_text(), "count": len(nodes), "nodes": nodes}
    except Exception as e:
        print(f"Inspection failed for title '{title_substring}': {e}")
        return {"error": str(e)}

# --- Compact UI inspector (LLM-friendly) ---

# Keep core structural/actionable controls
_WHITELIST_TYPES = {
    "Window", "Pane", "Group", "Tab", "TabItem",
    "MenuBar", "Menu", "MenuItem",
    "ToolBar", "StatusBar", "TitleBar",
    "Button", "Edit", "ComboBox", "CheckBox", "RadioButton",
    "List", "ListItem", "Tree", "TreeItem",
    "Text", "Hyperlink", "Image",
}

# Commonly noisy controls we can skip by default
_PRUNE_TYPES = {
    "ScrollBar", "Thumb", "Separator", "Spinner", "Slider",
}

def _norm_rect(rect, win_rect):
    """
    Normalize rect to window-relative [x,y,w,h] within [0..1] and 2-decimal precision.
    rect, win_rect are [l,t,r,b].
    """
    try:
        wl, wt, wr, wb = win_rect
        w = float(max(1, (wr - wl)))
        h = float(max(1, (wb - wt)))
        x = (float(rect[0]) - wl) / w
        y = (float(rect[1]) - wt) / h
        ww = (float(rect[2]) - float(rect[0])) / w
        hh = (float(rect[3]) - float(rect[1])) / h
        return (round(x, 2), round(y, 2), round(ww, 2), round(hh, 2))
    except Exception:
        return (0.0, 0.0, 0.0, 0.0)

def _is_visible(rect):
    """Reject zero/negative area rectangles."""
    try:
        return (rect[2] > rect[0]) and (rect[3] > rect[1]) and ((rect[2] - rect[0]) * (rect[3] - rect[1]) > 0)
    except Exception:
        return False

def _truncate(s, max_len):
    if not s:
        return ""
    s = str(s).strip()
    return (s[: max_len - 1] + "…") if len(s) > max_len else s

def _collapse_siblings(labels):
    """
    Collapse consecutive duplicate keys as 'label × N'.
    labels: list of tuples (indent: str, label: str, key: str)
    """
    out = []
    i = 0
    n_labels = len(labels)
    while i < n_labels:
        indent, label, key = labels[i]
        n = 1
        j = i + 1
        while j < n_labels and labels[j][2] == key:
            n += 1
            j += 1
        out.append(f"{indent}{label} × {n}" if n > 1 else f"{indent}{label}")
        i = j
    return out

def _compact_nodes(root, max_depth, max_nodes, text_max_chars):
    """
    BFS traversal emitting:
      - outline: list[str] with stable 'path' (e.g., 0.2.1), type, truncated name, normalized rect
      - text: aggregated surface text from Text/Edit controls (bounded)
      - stats: lightweight counters
    """
    # Window rectangle basis
    try:
        wr = root.rectangle()
        win_rect = [wr.left, wr.top, wr.right, wr.bottom]
    except Exception:
        win_rect = [0, 0, 2000, 1200]

    queue = [(root, 0, "0")]
    nodes_seen = 0
    outline_labels = []
    text_buf = []
    try:
        max_depth = max(0, int(max_depth))
    except Exception:
        max_depth = 8
    try:
        max_nodes = max(1, int(max_nodes))
    except Exception:
        max_nodes = 800

    while queue and nodes_seen < max_nodes:
        ctrl, depth, path = queue.pop(0)
        nodes_seen += 1

        # Read properties defensively
        try:
            info = ctrl.element_info
            name = getattr(info, "name", None) or ""
            ctype = getattr(info, "control_type", None) or "Unknown"
            r = ctrl.rectangle()
            rect = [r.left, r.top, r.right, r.bottom]
        except Exception:
            name, ctype, rect = "", "Unknown", [0, 0, 0, 0]

        # Prune by type/visibility
        if ctype in _PRUNE_TYPES:
            continue
        if not _is_visible(rect):
            continue
        if ctype not in _WHITELIST_TYPES and ctype != "Unknown":
            # Keep skeleton for unknowns only if visible (already checked)
            pass

        nr = _norm_rect(rect, win_rect)  # normalized rect in [0..1], 2dp
        name_t = _truncate(name, 60)
        indent = "  " * depth
        label = f"[{path}] {ctype} \"{name_t}\" {nr}"
        # Dedup key (per level)
        key = f"{ctype}|{name_t}|{nr[0]},{nr[1]},{nr[2]},{nr[3]}|{depth}"
        outline_labels.append((indent, label, key))

        # Aggregate surface text
        if ctype in ("Text", "Edit") and name_t:
            cur_len = len(" ".join(text_buf))
            if cur_len < text_max_chars:
                remain = text_max_chars - cur_len
                text_buf.append(_truncate(name_t, remain))

        # Children traversal
        if depth < max_depth:
            try:
                children = ctrl.children()
            except Exception:
                children = []
            for idx, ch in enumerate(children):
                queue.append((ch, depth + 1, f"{path}.{idx}"))

    outline = _collapse_siblings(outline_labels)
    text = _truncate(" ".join([t for t in text_buf if t]), text_max_chars)

    return {
        "outline": outline,
        "text": text,
        "stats": {
            "emitted_lines": len(outline),
            "nodes_traversed": nodes_seen,
            "max_depth": max_depth,
        },
        "window_rect_norm_basis": [0, 0, 1, 1],
    }

def inspect_window_compact(title_substring, max_depth=None, max_nodes=None, text_max_chars=1200):
    """
    Compact UIA inspection (LLM-friendly):
      - Returns: { window_title, outline, text, stats }
      - No full nodes array by default.
    """
    try:
        desktop = Desktop(backend="uia")
        pattern = _compile_title_pattern(title_substring, allow_regex=True, contains=True, ignore_case=True)
        win = desktop.window(title_re=pattern, found_index=0)
        win.wait("exists enabled visible", timeout=settings.ui_timeout)

        if max_depth is None:
            max_depth = settings.max_ui_depth
        if max_nodes is None:
            max_nodes = settings.max_ui_nodes

        root = win.wrapper_object()
        compact = _compact_nodes(root, max_depth=max_depth, max_nodes=max_nodes, text_max_chars=text_max_chars)
        compact["window_title"] = win.window_text()
        return compact
    except Exception as e:
        print(f"Compact inspection failed for title '{title_substring}': {e}")
        return {"error": str(e)}


def inspect_foreground_window_compact(max_depth=None, max_nodes=None, text_max_chars=1200):
    """
    Compact inspection for the currently active (foreground) window.
    Returns: { window_title, outline, text, stats } or {error}
    """
    try:
        desktop = Desktop(backend="uia")

        win = None
        # Prefer API if available
        try:
            win = desktop.get_active()  # UIAWrapper on newer pywinauto
        except Exception:
            win = None

        # Fallbacks
        if win is None:
            try:
                # Try first top-level as a last resort
                wins = desktop.windows()
                win = wins[0] if wins else None
            except Exception:
                win = None

        if win is None:
            return {"error": "No active window found"}

        # Determine wrapper/root
        try:
            root = win.wrapper_object() if hasattr(win, "wrapper_object") else win
        except Exception:
            root = win

        # Title best-effort
        try:
            title = win.window_text()
        except Exception:
            try:
                title = root.window_text() if hasattr(root, "window_text") else ""
            except Exception:
                title = ""

        if max_depth is None:
            max_depth = settings.max_ui_depth
        if max_nodes is None:
            max_nodes = settings.max_ui_nodes

        compact = _compact_nodes(root, max_depth=int(max_depth), max_nodes=int(max_nodes), text_max_chars=int(text_max_chars))
        compact["window_title"] = title
        return compact
    except Exception as e:
        print(f"Foreground compact inspection failed: {e}")
        return {"error": str(e)}
