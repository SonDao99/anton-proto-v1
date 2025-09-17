from langgraph.graph import StateGraph, END

def decide(state: dict) -> dict:
    msg = state.get("message","")
    actions = []
    if "click" in msg.lower():
        actions.append({"type":"click","x":200,"y":200})
    return {"message": msg, "actions": actions}

from .automation import click_at

def act(state: dict) -> dict:
    for a in state.get("actions", []):
        if a["type"] == "click":
            click_at(a["x"], a["y"])
    return state

graph = StateGraph(dict)
graph.add_node("decide", decide)
graph.add_node("act", act)
graph.set_entry_point("decide")
graph.add_edge("decide", "act")
graph.add_edge("act", END)
app_graph = graph.compile()

def run_agent(message: str) -> dict:
    res = app_graph.invoke({"message": message})
    return {"done": True, "actions": res.get("actions", [])}