from typing import Optional
from pydantic import BaseModel, Field, conint
from langchain_core.tools import StructuredTool
from ...automation.uia import click_at, type_text, focus_by_title, click_element
import uuid


class ClickArgs(BaseModel):
    x: conint(ge=0, le=10000) = Field(..., description="X pixel coordinate")
    y: conint(ge=0, le=10000) = Field(..., description="Y pixel coordinate")


class TypeArgs(BaseModel):
    text: str = Field(
        ...,
        description="Exact text to type. SendKeys grammar: '^'=Ctrl, '+'=Shift, '%'=Alt. Examples: '^a^c' (Ctrl+A then Ctrl+C), '^(ac)' (hold Ctrl across a and c), 'text{ENTER}', '{CTRL down}a{CTRL up}'. Do not use '^{a}' or '^{c}'.",
        min_length=1,
        max_length=2000,
    )


class FocusArgs(BaseModel):
    title_substring: str = Field(
        ...,
        description="Window title matcher: case-insensitive 'contains'. Wrap with /.../ to use regex.",
        min_length=1,
        max_length=200,
    )

class ClickElementArgs(BaseModel):
    title_substring: str = Field(
        ...,
        description="Window title matcher: case-insensitive 'contains'. Wrap with /.../ to use regex.",
        min_length=1,
        max_length=200,
    )
    automation_id: Optional[str] = Field(
        default=None, description="Exact AutomationId to match (optional)"
    )
    name: Optional[str] = Field(
        default=None, description="Exact Name to match (optional)"
    )
    control_type: Optional[str] = Field(
        default=None, description="Exact ControlType to match (optional)"
    )
    index: int = Field(
        default=0,
        ge=0,
        le=10000,
        description="If multiple elements match, zero-based index to select",
    )


def _click_impl(x: int, y: int) -> str:
    run_id = uuid.uuid4().hex[:8]
    return f"clicked run_id={run_id}" if click_at(x, y) else f"failed run_id={run_id}"


def _type_impl(text: str) -> str:
    run_id = uuid.uuid4().hex[:8]
    return f"typed run_id={run_id}" if type_text(text) else f"failed run_id={run_id}"


def _focus_impl(title_substring: str) -> str:
    run_id = uuid.uuid4().hex[:8]
    print("yo")
    return f"focused run_id={run_id}" if focus_by_title(title_substring) else f"not found run_id={run_id}"

def _click_element_impl(
    title_substring: str,
    automation_id: Optional[str] = None,
    name: Optional[str] = None,
    control_type: Optional[str] = None,
    index: int = 0,
) -> str:
    run_id = uuid.uuid4().hex[:8]
    ok = click_element(
        title_substring=title_substring,
        automation_id=automation_id,
        name=name,
        control_type=control_type,
        index=index,
    )
    return f"clicked run_id={run_id}" if ok else f"not found run_id={run_id}"


ui_click = StructuredTool.from_function(
    func=_click_impl,
    name="ui_click",
    description="Click at absolute screen coordinates (x,y) in pixels.",
    args_schema=ClickArgs,
)

ui_type = StructuredTool.from_function(
    func=_type_impl,
    name="ui_type",
    description="Type into the focused window. SendKeys: '^'=Ctrl, '+'=Shift, '%'=Alt. Use '^a^c' (Ctrl+A then Ctrl+C) or '^(ac)'. Named keys require braces: {ENTER}, {ESC}, {TAB}. Avoid '^{a}'/'^{c}' (braces are only for named keys).",
    args_schema=TypeArgs,
)

ui_focus = StructuredTool.from_function(
    func=_focus_impl,
    name="ui_focus",
    description="Focus the first window whose title contains this text (case-insensitive). Wrap with /.../ to use a regex.",
    args_schema=FocusArgs,
)

ui_click_element = StructuredTool.from_function(
    func=_click_element_impl,
    name="ui_click_element",
    description="Click a UI Automation element by attributes (automation_id/name/control_type) within the first window matching title_substring. Title match is case-insensitive 'contains'; wrap with /.../ to use a regex. If multiple elements match, use index.",
    args_schema=ClickElementArgs,
)
