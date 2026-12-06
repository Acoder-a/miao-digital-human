import operator
from typing import Annotated, TypedDict


class JobGraphState(TypedDict, total=False):
    """Graph values contain only opaque references, controlled codes and counters."""

    job_id: str
    kind: str
    account_id: str
    payload: dict[str, str]
    step_id: str
    step_results: Annotated[dict[str, str], operator.or_]
    verifications: Annotated[dict[str, str], operator.or_]
    retry_counts: Annotated[dict[str, int], operator.or_]
    feedback: Annotated[dict[str, str], operator.or_]
    error: str
    final_result: str
