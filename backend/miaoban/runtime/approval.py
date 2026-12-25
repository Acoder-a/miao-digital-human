import os

from langgraph.types import interrupt


def approval_reason(job, settings):
    actions = [step.action for step in job.steps]
    if actions.count("edit") >= 4 or ("edit" in actions and settings.image_api_key):
        return "image_generation"
    if "plan_travel" in actions and settings.baidu_maps_api_key:
        return "travel_plan"
    if "transcribe" in actions and os.getenv("DASHSCOPE_API_KEY", "").strip():
        return "cloud_asr"
    return None


def review_plan(scheduler, state):
    job = scheduler.require_job(state["job_id"])
    reason = approval_reason(job, scheduler.make_context(job.id).settings)
    if not reason:
        return {}
    decision = interrupt({"reason": reason,
                          "image_count": sum(step.action == "edit" for step in job.steps),
                          "estimated_cny": None})
    if not isinstance(decision, dict) or decision.get("approved") is not True:
        return {"error": "declined"}
    scheduler.apply_overrides(job.id, decision.get("overrides") or {})
    scheduler.record_approval(job.id)
    return {}


def ask_user_question(
    question: str,
    options: list[str],
    *,
    reason: str = "clarification",
    default: str | None = None,
) -> str:
    """执行中途通用人机提问（借鉴 Apeiron AskUserQuestion）：挂起图等待用户点选或回复。"""
    clean_options = [str(opt).strip()[:80] for opt in options if str(opt).strip()][:6]
    decision = interrupt(
        {
            "type": "ask_user_question",
            "reason": reason,
            "question": question.strip()[:240],
            "options": clean_options,
            "default": default,
        }
    )
    if isinstance(decision, dict):
        answer = str(decision.get("answer") or "").strip()
        if answer:
            return answer
        if decision.get("approved") is False:
            raise ValueError("用户取消了本次提问")
    return default or (clean_options[0] if clean_options else "")
