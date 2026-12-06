import asyncio


def within_step_timeout(action, operation):
    seconds = {"edit": 600, "transcribe": 21600, "report": 1800, "plan_travel": 1500}
    return asyncio.wait_for(operation, timeout=seconds.get(action, 180))
