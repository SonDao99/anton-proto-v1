import json
from typing import Optional, List
from pydantic import BaseModel, Field
from langchain_core.tools import StructuredTool
from ...automation.uia import inspect_window, inspect_window_compact, inspect_foreground_window_compact


class InspectArgs(BaseModel):
    title_substring: str = Field(
        ...,
        description="Window title matcher: case-insensitive 'contains'. Wrap with /.../ to use regex.",
    )
    max_depth: int = Field(default=10, description="How deep to traverse the UIA tree")
    max_nodes: int = Field(default=1000, description="Safety cap to avoid huge payloads")
    include_props: Optional[List[str]] = Field(
        default=["name", "control_type", "automation_id", "rect"],
        description="Properties to include in the response",
    )


def _inspect_impl(
    title_substring: str,
    max_depth: int = 10,
    max_nodes: int = 10000,
    include_props: Optional[List[str]] = None,
) -> str:
    result = inspect_window(title_substring, max_depth, max_nodes)

    if "error" in result:
        return json.dumps({"error": result["error"]})

    # Filter properties if specified
    if include_props:
        filtered_nodes = []
        for node in result.get("nodes", []):
            filtered_node = {
                k: v
                for k, v in node.items()
                if k in include_props or k in ["id", "parent_id"]
            }
            filtered_nodes.append(filtered_node)
        result["nodes"] = filtered_nodes

    # Create a short human-readable outline for quick scanning
    nodes = result.get("nodes", [])
    parent_map = {n["id"]: n.get("parent_id") for n in nodes}

    def depth_of(nid):
        d = 0
        while parent_map.get(nid) is not None:
            nid = parent_map[nid]
            d += 1
        return d

    outline = []
    for n in nodes:
        indent = "  " * depth_of(n["id"])
        outline.append(
            f'{indent}{n.get("control_type", "Unknown")} "{n.get("name", "")}" #{n.get("automation_id", "")}'
        )

    result["outline"] = outline[:200]  # clip for safety
    return json.dumps(result, ensure_ascii=False)


ui_inspect = StructuredTool.from_function(
    name="ui_inspect",
    description="Inspect UI Automation tree for the first window whose title contains the given text (case-insensitive). Wrap with /.../ to use a regex. Returns JSON with nodes (name, control_type, automation_id, rect) and a readable outline.",
    func=_inspect_impl,
    args_schema=InspectArgs,
)

# --- Compact inspector tool (LLM-friendly) ---

class InspectCompactArgs(BaseModel):
    title_substring: str = Field(
        ...,
        description="Window title matcher: case-insensitive 'contains'. Wrap with /.../ to use a regex.",
    )
    max_depth: int = Field(default=8, description="Max depth to traverse (compact mode)")
    max_nodes: int = Field(default=800, description="Max nodes visited (cap)")
    text_max_chars: int = Field(default=1200, description="Ceiling for aggregated surface text length")

def _inspect_compact_impl(
    title_substring: str,
    max_depth: int = 8,
    max_nodes: int = 800,
    text_max_chars: int = 1200,
) -> str:
    result = inspect_window_compact(
        title_substring=title_substring,
        max_depth=max_depth,
        max_nodes=max_nodes,
        text_max_chars=text_max_chars,
    )
    if "error" in result:
        return json.dumps({"error": result["error"]})
    # Extra safety clipping for outlines
    outline = result.get("outline", [])
    if isinstance(outline, list):
        result["outline"] = outline[:300]
    return json.dumps(result, ensure_ascii=False)

ui_inspect_compact = StructuredTool.from_function(
    name="ui_inspect_compact",
    description="Compact UI Automation inspection returning a short outline + aggregated text (LLM-friendly). Title match is case-insensitive 'contains' or /regex/.",
    func=_inspect_compact_impl,
    args_schema=InspectCompactArgs,
)


# --- Foreground compact inspector tool (LLM-friendly) ---

class InspectForegroundArgs(BaseModel):
    max_depth: int = Field(default=8, description="Max depth to traverse (compact mode)")
    max_nodes: int = Field(default=800, description="Max nodes visited (cap)")
    text_max_chars: int = Field(default=1200, description="Ceiling for aggregated surface text length")

def _inspect_foreground_compact_impl(
    max_depth: int = 8,
    max_nodes: int = 800,
    text_max_chars: int = 1200,
) -> str:
    result = inspect_foreground_window_compact(
        max_depth=max_depth,
        max_nodes=max_nodes,
        text_max_chars=text_max_chars,
    )
    if "error" in result:
        return json.dumps({"error": result["error"]})
    outline = result.get("outline", [])
    if isinstance(outline, list):
        result["outline"] = outline[:300]
    return json.dumps(result, ensure_ascii=False)

ui_inspect_foreground = StructuredTool.from_function(
    name="ui_inspect_foreground",
    description="Compactly inspect the currently active window (outline + aggregated text). Use when the title is unknown.",
    func=_inspect_foreground_compact_impl,
    args_schema=InspectForegroundArgs,
)
