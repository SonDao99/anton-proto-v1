from .ui import ui_click, ui_type, ui_focus, ui_click_element
from .inspect import ui_inspect, ui_inspect_compact, ui_inspect_foreground

# Export all tools for easy importing
TOOLS = [ui_click, ui_type, ui_focus, ui_click_element, ui_inspect, ui_inspect_compact, ui_inspect_foreground]

__all__ = ["ui_click", "ui_type", "ui_focus", "ui_click_element", "ui_inspect", "ui_inspect_compact", "ui_inspect_foreground", "TOOLS"]
