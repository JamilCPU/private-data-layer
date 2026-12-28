"""Run separate reader and writer processes behind the private gateway."""

import os
from datetime import date

import httpx
import psycopg
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from ledger import Amount, Entry, Key, Nutrient, Positive, advance, portion, summary
from middleware import SharedSecretMiddleware


def current(db):
    rows = db.execute(
        "SELECT DISTINCT ON (entry_key) payload FROM nutrition.events ORDER BY entry_key, revision DESC"
    )
    return {e.key: e for (p,) in rows for e in [Entry.model_validate(p)]}


def used(entries, key, exclude=None):
    return sum(
        i.quantity
        for e in entries.values()
        if e.status == "eaten" and e.key != exclude
        for i in e.items
        if i.batch_key == key
    )


def prepare(entries, entry):
    for key in {i.batch_key for i in entry.items if i.batch_key}:
        if key not in entries:
            raise ValueError("Unknown batch")
        consumed = used(entries, key, entry.key)
        for item in entry.items:
            if item.batch_key == key:
                part = portion(entries[key], item.quantity, consumed)
                item.nutrients = part["nutrients"]
                item.incomplete = part["incomplete"]
                consumed += item.quantity
    return advance(entries.get(entry.key), entry)


def post(entry):
    device = os.environ["INGEST_DEVICE"]
    event = {
        "entry_key": entry.key,
        "revision": entry.revision,
        "payload": entry.model_dump(mode="json"),
    }
    url = httpx.URL(os.environ["INGEST_URL"])
    if url.scheme != "https":
        raise ValueError("HTTPS required")
    response = httpx.post(
        url,
        headers={"Authorization": "Bearer " + os.environ["INGEST_TOKEN"]},
        json={"source": "nutrition", "device": device, "events": [event]},
        timeout=10,
    )
    response.raise_for_status()
    if response.json()["inserted"] != 1:
        raise ValueError("Conflict. Read before retrying.")


def connect():
    return psycopg.connect(os.environ["READER_DSN"], connect_timeout=5)


def build(mode):
    m = FastMCP(
        "nutrition-" + mode, host="0.0.0.0", stateless_http=True, json_response=True
    )
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False)
    if mode == "reader":

        @m.tool(annotations=read)
        def day_log(
            day: date, zone: str, targets: dict[Nutrient, Amount] | None = None
        ) -> dict:
            """Use IANA zone and local day. Only eaten items count. Incomplete totals are partial."""
            with connect() as db:
                return summary(list(current(db).values()), day, zone, targets or {})

        @m.tool(annotations=read)
        def batches() -> list[dict]:
            """List cooked batches, ingredients and remaining grams across all days."""
            with connect() as db:
                entries = current(db)
            return [
                {
                    "batch": e.model_dump(mode="json"),
                    "remaining_g": round(e.yield_g - used(entries, e.key), 6),
                }
                for e in entries.values()
                if e.status == "batch"
            ]

        @m.tool(annotations=read)
        def preview_portion(key: Key, grams: Positive) -> dict:
            """Preview a weighed cooked portion without logging it."""
            with connect() as db:
                entries = current(db)
            return portion(entries[key], grams, used(entries, key))
    elif mode == "writer":

        @m.tool(
            annotations=ToolAnnotations(
                readOnlyHint=False, destructiveHint=False, idempotentHint=True
            )
        )
        def save_entry(entry: Entry) -> dict:
            """Save a plan, confirmed meal or cooked batch. Use a stable unique key and revision 1. Retry unchanged. Correct by replacing the entire meal at revision +1. Only use eaten after confirmation. Give nutrients for stated amounts, omit unknowns. For batch portions use source=batch, batch_key, grams in g and empty nutrients. Only include retained oils."""
            with connect() as db:
                db.execute("SET LOCAL lock_timeout = '5s'")
                db.execute("SELECT pg_advisory_xact_lock(748228412)")
                changed = prepare(current(db), entry)
                if changed:
                    post(entry)
            return {"key": entry.key, "revision": entry.revision, "inserted": changed}
    else:
        raise ValueError("Unknown mode")
    return m


def app():
    return SharedSecretMiddleware(
        build(os.environ["MODE"]).streamable_http_app(), os.environ["GATEWAY_SECRET"]
    )
