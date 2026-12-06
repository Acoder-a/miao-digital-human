import asyncio
import json
from pathlib import Path

import httpx
import pytest

from miaoban.infra.config import Settings
from miaoban.agents.router import DecisionProviderManager, LLMDecisionProvider, RuleBasedDecisionProvider
from miaoban.models import LLMClient
from miaoban.infra.store import Store


CASES = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
ROUTING_CASES = [case for case in CASES if "text" in case]


@pytest.mark.parametrize("case", ROUTING_CASES, ids=[case["id"] for case in ROUTING_CASES])
def test_routing(case, tmp_path):
    async def run():
        calls = 0
        proposal = case.get("proposal")

        def respond(request):
            nonlocal calls
            calls += 1
            assert request.url.host == "offline.invalid"
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(proposal)}}]})

        settings = Settings("https://offline.invalid/v1", "synthetic" if proposal else "",
                            "offline", tmp_path, "flash", "plus", "image")
        llm = LLMClient(settings, Store(tmp_path / "account.db"), httpx.MockTransport(respond))
        try:
            manager = DecisionProviderManager(LLMDecisionProvider(llm), RuleBasedDecisionProvider())
            result = await manager.decide(case["text"], requested_route=case.get("requested_route"))
        finally:
            await llm.close()
        assert result.route == case["route"]
        assert calls == int(proposal is not None and "requested_route" not in case)
        if proposal and proposal.get("clarification_question"):
            assert result.needs_clarification
        if case["id"] in {"low-confidence", "unregistered-route", "model-cannot-authorize", "cycle-denied"}:
            assert result.provider == "rule" and result.error
        if result.route == "compound":
            assert result.sub_tasks[1]["depends_on"] == [0]

    asyncio.run(run())
