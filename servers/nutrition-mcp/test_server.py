import asyncio

import httpx
import pytest

from server import build, post, prepare
from test_ledger import meal


def test_tools():
    for mode, names in [
        ("reader", {"batches", "preview_portion", "day_log"}),
        ("writer", {"save_entry"}),
    ]:
        tools = asyncio.run(build(mode).list_tools())
        assert {t.name for t in tools} == names
        assert all(t.annotations.readOnlyHint == (mode == "reader") for t in tools)


def test_portions():
    batch = meal(key="pot", status="batch", yield_g=200)

    def bowl(key, qty, rev=1):
        return meal(
            status="eaten",
            key=key,
            revision=rev,
            items=[
                {
                    "food": "portion",
                    "unit": "g",
                    "quantity": qty,
                    "source": "batch",
                    "batch_key": "pot",
                    "nutrients": {},
                }
            ],
        )

    entries = {"pot": batch}
    first = bowl("a", 120)
    assert prepare(entries, first)
    assert first.items[0].nutrients["kcal"] == 105
    entries["a"] = first
    assert not prepare(entries, bowl("a", 120))
    assert prepare(entries, bowl("a", 150, 2))
    with pytest.raises(ValueError):
        prepare(entries, bowl("b", 81))


def test_ingest(monkeypatch):
    monkeypatch.setenv("INGEST_URL", "https://example.invalid/v1/ingest")
    monkeypatch.setenv("INGEST_DEVICE", "test")
    monkeypatch.setenv("INGEST_TOKEN", "fixture")

    def send(url, headers, json, timeout):
        assert (
            json["source"] == "nutrition" and json["events"][0]["entry_key"] == "bowl"
        )
        assert headers["Authorization"] == "Bearer fixture"
        return httpx.Response(
            200, json={"inserted": 1}, request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(httpx, "post", send)
    post(meal())


def test_mcp_round_trip(monkeypatch):
    from unittest.mock import MagicMock

    import server

    rows = {}
    db = MagicMock()
    db.execute.return_value = []
    monkeypatch.setattr(server, "connect", lambda: db)
    monkeypatch.setattr(server, "current", lambda db: rows)
    monkeypatch.setattr(server, "post", lambda e: rows.update({e.key: e}))
    writer = build("writer")
    reader = build("reader")

    async def run():
        batch = meal(key="pot", status="batch", yield_g=250)
        await writer.call_tool("save_entry", {"entry": batch.model_dump(mode="json")})
        assert "pot" in rows
        assert "250" in str(await reader.call_tool("batches", {}))
        assert "150" in str(
            await reader.call_tool("preview_portion", {"key": "pot", "grams": 100})
        )
        await writer.call_tool(
            "save_entry", {"entry": meal(status="eaten").model_dump(mode="json")}
        )
        assert "175" in str(
            await reader.call_tool(
                "day_log", {"day": "2026-01-02", "zone": "America/Chicago"}
            )
        )

    asyncio.run(run())
