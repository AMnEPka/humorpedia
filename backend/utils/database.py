"""Database utilities"""
from pymongo import AsyncMongoClient
import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
import os
from urllib.parse import quote_plus

_client = None
_db = None
_read_database = ContextVar("humorpedia_read_database", default=None)


@contextmanager
def scoped_read_database(database):
    """Bind existing public readers to this task only; never replace the client."""
    token = _read_database.set((asyncio.current_task(), database))
    try:
        yield
    finally:
        _read_database.reset(token)


def _build_mongo_url_from_parts() -> str:
    host = os.environ.get("MONGO_HOST", "localhost")
    port = os.environ.get("MONGO_PORT", "27017")
    user = os.environ.get("MONGO_USER")
    password = os.environ.get("MONGO_PASSWORD")
    auth_source = os.environ.get("MONGO_AUTH_SOURCE", "admin")

    if user and password is not None:
        user_q = quote_plus(user)
        pass_q = quote_plus(password)
        # authSource is required when authenticating against admin but using a different DB
        return f"mongodb://{user_q}:{pass_q}@{host}:{port}/?authSource={auth_source}"

    return f"mongodb://{host}:{port}"


async def get_db():
    """Get database instance with optimized connection pool"""
    global _client, _db
    binding = _read_database.get()
    if binding is not None and binding[0] is asyncio.current_task():
        return binding[1]

    if _db is None:
        mongo_url = os.environ.get("MONGO_URL") or _build_mongo_url_from_parts()
        db_name = os.environ.get("DB_NAME", "humorpedia")
        
        # Configure connection pool for high-load scenarios
        # maxPoolSize: max number of connections in the pool
        # minPoolSize: min number of connections to maintain
        # maxIdleTimeMS: close idle connections after 45s
        # serverSelectionTimeoutMS: timeout for server selection
        _client = AsyncMongoClient(
            mongo_url,
            maxPoolSize=50,          # Up to 50 concurrent connections
            minPoolSize=10,          # Always maintain 10 connections
            maxIdleTimeMS=45000,     # Close idle connections after 45s
            serverSelectionTimeoutMS=5000,  # 5s timeout for server selection
        )
        _db = _client[db_name]
    
    return _db


async def close_db():
    """Close database connection"""
    global _client, _db
    # Detach before awaiting: no caller can reuse a closing/failed client.
    client, _client, _db = _client, None, None
    if client is not None:
        await client.close()
