from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from miaoban.runtime.graph_state import JobGraphState
from miaoban.runtime.state import JobState

from .approval import review_plan


def build_job_graph(scheduler, saver):
    """Run validated native actions in dependency layers, with a single durable graph."""
    nodes = {
        "inspect_image": "inspect_image", "edit": "edit_image",
        "collage": "collage", "event": "expression", "transcribe": "transcribe",
        "report": "generate_report", "extract": "extract_tasks", "search": "search_memory",
        "plan_travel": "plan_travel",
        "collect_sources": "collect_sources", "compose_narrative": "compose_narrative",
        "render_chronicle": "render_chronicle",
        "workspace_task": "workspace_task",
    }

    async def validate_input(state):
        scheduler.validate_job(state["job_id"])
        return {}

    async def approval(state):
        return review_plan(scheduler, state)

    async def dispatch(_state):
        return {}

    def ready(state):
        if state.get("error"):
            return END
        job = scheduler.require_job(state["job_id"])
        completed = {step.step_id for step in job.steps if step.status == JobState.succeeded}
        if len(completed) == len(job.steps):
            return "finish"
        selected = [step for step in job.steps if step.step_id not in completed
                    and all(dep in completed for dep in step.dependencies)]
        if not selected:
            raise RuntimeError("invalid_dependencies")
        return [Send(nodes[step.action], {"job_id": job.id, "step_id": step.step_id})
                for step in selected]

    async def execute(state):
        return await scheduler.run_step(state["job_id"], state["step_id"], get_stream_writer())

    async def after_steps(_state):
        return {}

    def after_verification(state):
        if any(state.get("feedback", {}).values()):
            return "reflect_and_repair"
        return "dispatch"

    async def reflect_and_repair(state):
        return await scheduler.repair_steps(state["job_id"], state["feedback"], get_stream_writer())

    async def finish(state):
        return {"final_result": state["job_id"]}

    graph = StateGraph(JobGraphState)
    graph.add_node("validate_input", validate_input)
    graph.add_node("approval", approval)
    graph.add_node("dispatch", dispatch)
    for name in nodes.values():
        graph.add_node(name, execute)
        graph.add_edge(name, "after_steps")
    graph.add_node("after_steps", after_steps)
    graph.add_node("reflect_and_repair", reflect_and_repair)
    graph.add_node("finish", finish)
    graph.add_edge(START, "validate_input")
    graph.add_edge("validate_input", "approval")
    graph.add_edge("approval", "dispatch")
    graph.add_conditional_edges("dispatch", ready, [*nodes.values(), "finish", END])
    graph.add_conditional_edges("after_steps", after_verification, ["dispatch", "reflect_and_repair"])
    graph.add_conditional_edges("reflect_and_repair", after_verification, ["dispatch", "reflect_and_repair"])
    graph.add_edge("finish", END)
    return graph.compile(checkpointer=saver)
