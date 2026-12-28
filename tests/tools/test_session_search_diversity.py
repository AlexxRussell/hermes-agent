"""One conversation with many mentions must not hide the next matching conversation."""
import json

import pytest

from hermes_cli.web_routers import sessions as sessions_router
from persistence.conversation.messages import NewMessage
from persistence.core.errors import TransientStoreError
from persistence_assembly import open_persistence, profile_scope
from tests.fixtures.storage_seed import seed_session
from tools.session_search_tool import session_search


@pytest.fixture
def store(tmp_path):
    with open_persistence(profile_scope(home=tmp_path), eager=True) as db:
        yield db


def _fill(db, busy_source):
    seed_session(db, "quiet", "cli")
    seed_session(db, "busy", busy_source)
    db.messages.append("quiet", NewMessage("user", "cedarmemo " + "report " * 30, timestamp=1))
    db.messages.append_batch("busy", [NewMessage("user", f"cedarmemo {i}", timestamp=i + 2) for i in range(700)])


@pytest.mark.parametrize("sort,source,expected", [
    (None, "cli", ["busy", "quiet"]),
    ("newest", "cli", ["busy", "quiet"]),
    ("newest", "cron", ["quiet", "busy"]),
])
def test_discovery_reaches_past_a_busy_session_without_promoting_cron(store, sort, source, expected):
    _fill(store, source)
    result = json.loads(session_search(query="cedarmemo", limit=2, sort=sort, persistence=store))
    assert [r["session_id"] for r in result["results"]] == expected


@pytest.mark.asyncio
async def test_session_search_endpoint_reaches_past_a_busy_session(store, monkeypatch):
    _fill(store, "cli")
    monkeypatch.setattr(sessions_router, "_with_db", lambda profile, read, **kw: read(store))
    found = await sessions_router.search_sessions(q="cedarmemo", limit=5)
    assert {r["session_id"] for r in found["results"]} == {"busy", "quiet"}


@pytest.mark.asyncio
async def test_session_search_endpoint_keeps_its_hits_when_the_second_read_fails(store, monkeypatch):
    _fill(store, "cli")
    seed_session(store, "titled", "cli", title="cedarmemo plan")
    first_read = store.search.search_messages

    def fail_the_spread_read(*args, **kwargs):
        if "spread" in kwargs:
            raise TransientStoreError("disk I/O error")
        return first_read(*args, **kwargs)
    monkeypatch.setattr(store.search, "search_messages", fail_the_spread_read)
    monkeypatch.setattr(sessions_router, "_with_db", lambda profile, read, **kw: read(store))
    found = await sessions_router.search_sessions(q="cedarmemo", limit=5)
    assert [r["session_id"] for r in found["results"]] == ["busy", "titled"]
