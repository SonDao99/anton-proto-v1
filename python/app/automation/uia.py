from pywinauto import mouse, keyboard
from pywinauto import Desktop, Application
from ..core.config import settings
import re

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
        return True
    except Exception as e:
        print(f"Click failed at ({x}, {y}): {e}")
        return False


def type_text(text: str) -> bool:
    """Type the exact text into the currently focused window, with safe-mode filtering."""
    try:
        if getattr(settings, "safe_mode", False):
            # pywinauto key syntax examples: %{F4} = Alt+F4, ^%{DEL} ~ Ctrl+Alt+Del (symbolic), %{TAB} = Alt+Tab
            dangerous = ["%{F4}", "^%{DEL}", "%{TAB}"]
            for seq in dangerous:
                if seq in text:
                    print(f"Blocked dangerous sequence in safe_mode: {seq}")
                    return False
        keyboard.send_keys(text, with_spaces=True)
        return True
    except Exception as e:
        print(f"Type failed for text '{text}': {e}")
        return False


def focus_by_title(title_substring: str) -> bool:
    """Focus the first top-level window whose title contains the given substring (case-insensitive)."""
    try:
        # Treat input as a literal substring, case-insensitive
        pattern = re.compile(re.escape(title_substring), re.IGNORECASE)

        desktop = Desktop(backend="uia")
        win = desktop.window(title_re=pattern, control_type="Window", found_index=0)

        # Wait for the window to exist and be visible
        win.wait("exists enabled visible", timeout=settings.ui_timeout)
        wrapper = win.wrapper_object()

        # If minimized, restore first
        try:
            if hasattr(wrapper, "is_minimized") and wrapper.is_minimized():
                wrapper.restore()
        except Exception:
            pass

        # Primary focus attempt via wrapper (UIA SetFocus)
        try:
            wrapper.set_focus()
            return True
        except Exception:
            # Fallback to spec-level focus
            try:
                win.set_focus()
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
        win = desktop.window(title_re=title_substring, found_index=0)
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
                return True
            # Fallback to clicking by rectangle center
            r = pick.rectangle()
            cx = int((r.left + r.right) / 2)
            cy = int((r.top + r.bottom) / 2)
            return click_at(cx, cy)
        except Exception as e:
            print(f"click_element: click failed - {e}")
            return False
    except Exception as e:
        print(f"click_element: unexpected error - {e}")
        return False


def inspect_window(title_substring: str, max_depth: int = None, max_nodes: int = None):
    """Inspect UI Automation tree for a window matching title_substring."""
    try:
        print("DEBUG HERE")
        desktop = Desktop(backend="uia")
        win = desktop.window(title_re=title_substring, found_index=0)
        win.wait("exists enabled visible", timeout=settings.ui_timeout)
        print(win)

        max_depth = max_depth or settings.max_ui_depth
        max_nodes = max_nodes or settings.max_ui_nodes

        root = win.wrapper_object()
        print(root)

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
