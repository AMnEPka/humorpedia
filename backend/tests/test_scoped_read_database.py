"""Task-scoped reuse cannot replace clients or escape into child tasks."""
import asyncio
import pytest
from utils import database


def test_nested_and_exception_scopes_restore_the_default_without_clients(monkeypatch):
    default, first, second = object(), object(), object()
    monkeypatch.setattr(database, "_db", default)
    original_client = database._client
    async def check():
        with database.scoped_read_database(first):
            assert await database.get_db() is first
            with pytest.raises(ValueError):
                with database.scoped_read_database(second):
                    assert await database.get_db() is second
                    raise ValueError("stop")
            assert await database.get_db() is first
        assert await database.get_db() is default
    asyncio.run(check())
    assert database._client is original_client and database._db is default


def test_concurrent_requests_and_new_child_tasks_do_not_share_bindings(monkeypatch):
    default, first, second = object(), object(), object()
    monkeypatch.setattr(database, "_db", default)
    async def check():
        reached = asyncio.Event()
        async def worker(value, signal):
            with database.scoped_read_database(value):
                if signal: reached.set()
                await reached.wait(); await asyncio.sleep(0)
                assert await database.get_db() is value
                assert await asyncio.create_task(database.get_db()) is default
            assert await database.get_db() is default
        await asyncio.gather(worker(first, True), worker(second, False))
        assert await database.get_db() is default
    asyncio.run(check())


def test_cancellation_resets_the_scope_before_outer_cleanup(monkeypatch):
    default, scoped = object(), object()
    monkeypatch.setattr(database, "_db", default)
    async def check():
        entered, after = asyncio.Event(), []
        async def worker():
            try:
                with database.scoped_read_database(scoped):
                    entered.set()
                    await asyncio.Future()
            finally:
                after.append(await database.get_db())
        task = asyncio.create_task(worker())
        await entered.wait(); task.cancel()
        with pytest.raises(asyncio.CancelledError): await task
        assert after == [default]
        assert await database.get_db() is default
    asyncio.run(check())
