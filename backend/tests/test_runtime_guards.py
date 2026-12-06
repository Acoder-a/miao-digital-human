from concurrent.futures import ThreadPoolExecutor
import sqlite3

from fastapi.testclient import TestClient
import pytest

from miaoban.api import create_app
from miaoban.context.compressor import recent_exchanges
from miaoban.infra.config import Settings
from miaoban.infra.store import Store
from miaoban.runtime.budget import BudgetExceeded
from miaoban.runtime.idempotency import CallLedger, UncertainCall, outbound
from miaoban.runtime.telemetry import RunJournal


def test_context_keeps_recent_complete_pairs():
    turns = [{"role": role, "text": text} for role, text in
             [("assistant", "orphan"), ("user", "long"), ("assistant", "old"),
              ("user", "new"), ("assistant", "yes")]]
    assert recent_exchanges(turns, 6) == ([{"user_text": "new", "reply_text": "yes"}], 0)


def test_unknown_delivery_blocks_restart_and_concurrent_resend(tmp_path, monkeypatch):
    store = Store(tmp_path / "one.db")
    monkeypatch.setenv("HARNESS_MAX_EXTERNAL_CALLS", "2")
    ledger = CallLedger(store)
    with ledger.scope("job", "step"), pytest.raises(ConnectionError):
        with outbound("image", "private input", 180000):
            raise ConnectionError()
    reopened = CallLedger(store)
    with reopened.scope("job", "step"), pytest.raises(UncertainCall):
        with outbound("image", "private input", 180000):
            pytest.fail("duplicate")
    with reopened.scope("job", "step"), pytest.raises(UncertainCall), outbound("image", "changed on resume", 180000):
        pytest.fail("ambiguous slot resent")

    def reserve(index):
        try:
            with reopened.scope("job", f"other-{index}"), outbound("image", index, 180000):
                return 1
        except BudgetExceeded:
            return 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(reserve, range(4))) == 1
    with store._db() as db:
        states = sorted(row[0] for row in db.execute("SELECT state FROM paid_calls"))
        assert states == ["completed", "in_flight"]
        assert "private input" not in str(list(db.iterdump()))


def test_cost_ceiling_and_unknown_price_do_not_dispatch(tmp_path, monkeypatch):
    monkeypatch.setenv("HARNESS_MAX_COST_CNY", "0.18")
    calls = CallLedger(Store(tmp_path / "budget.db"))
    with calls.scope("job", "step"):
        with outbound("image", "first", 180000):
            pass
        for estimate in (1, None):
            with pytest.raises(BudgetExceeded), outbound("next", str(estimate), estimate):
                pytest.fail("over budget")


def test_append_only_audit_and_account_query(tmp_path):
    app = create_app(Settings("https://offline.invalid", "", "local", tmp_path, "a", "b", "c"))
    path = "/api/v1/audit/events"
    with TestClient(app) as client:
        assert client.get(path).status_code == 401
        headers = {}
        for name in ["alice", "bob"]:
            response = client.post("/api/v1/auth/register", json={"username": name, "password": "sample-password"})
            headers[name] = {"Authorization": "Bearer " + response.json()["access_token"]}
        store = app.state.runtime_registry.get("alice").store
        journal = RunJournal(store)
        journal.event("a-private-reference", "run_started", state="running")
        with store._db() as db:
            for sql in ["INSERT OR REPLACE INTO audit_events(id,run_ref,event) VALUES(1,\u0027x\u0027,\u0027other\u0027)","DELETE FROM audit_events", "UPDATE audit_events SET event='other'"]:
                with pytest.raises(sqlite3.IntegrityError):
                    db.execute(sql)
        page = client.get(path, headers=headers["alice"]).json()
        assert len(page["events"]) == 1 and "a-private-reference" not in str(page)
        assert not client.get(path, headers=headers["bob"]).json()["events"]
        assert client.get(path, params={"after": page["next_cursor"]}, headers=headers["bob"]).status_code == 400
        assert not client.get(path, params={"after": page["next_cursor"]}, headers=headers["alice"]).json()["events"]

def test_lost_model_response_calls_transport_only_once(tmp_path):
    import asyncio
    import httpx
    from miaoban.models import LLMClient, ModelError

    store = Store(tmp_path / "one.db")
    seen = []
    def drop(request):
        seen.append(request.url.path)
        raise httpx.ReadTimeout("lost response", request=request)

    async def scenario():
        config = Settings("https://offline.invalid", "test", "local", tmp_path, "a", "b", "c")
        client = LLMClient(config, store, httpx.MockTransport(drop))
        try:
            for error in (ModelError, UncertainCall):
                with CallLedger(store).scope("same-job", "report"), pytest.raises(error):
                    await client.request("a", [{"role": "user", "content": "sample"}])
        finally:
            await client.close()
    asyncio.run(scenario())
    assert seen == ["/chat/completions"]
