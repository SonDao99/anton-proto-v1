import json
from typing import Optional, List
from pydantic import BaseModel, Field
from langchain_core.tools import StructuredTool
from ...automation.uia import inspect_window


class InspectArgs(BaseModel):
    title_substring: str = Field(
        ..., description="Regex substring to pick the target window"
    )
    max_depth: int = Field(default=2, description="How deep to traverse the UIA tree")
    max_nodes: int = Field(default=150, description="Safety cap to avoid huge payloads")
    include_props: Optional[List[str]] = Field(
        default=["name", "control_type", "automation_id", "rect"],
        description="Properties to include in the response",
    )


def _inspect_impl(
    title_substring: str,
    max_depth: int = 2,
    max_nodes: int = 150,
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
    description="Inspect UI Automation tree for a window matching title_substring; returns JSON with nodes (name, control_type, automation_id, rect) and a readable outline.",
    func=_inspect_impl,
    args_schema=InspectArgs,
)
