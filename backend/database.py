"""
PostgreSQL access.

The server and login come from the standard PGHOST, PGPORT, PGUSER, PGPASSWORD and
PGDATABASE variables: docker-compose.yml sets them, and backend/.env can set them when
the backend runs outside Docker.
"""
import os
import threading
from typing import ContextManager, Optional

from dotenv import load_dotenv
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), ".env"))

_pool: Optional[ConnectionPool] = None
_pool_lock = threading.Lock()


def _get_pool() -> ConnectionPool:
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ConnectionPool(
                kwargs={"row_factory": dict_row, "connect_timeout": 5},
                min_size=1,
                max_size=10,
                timeout=10,
                check=ConnectionPool.check_connection,   # replaces connections lost in a database restart
                open=True,
            )
        return _pool


def connection() -> ContextManager[Connection]:
    """`with connection() as conn:` is one transaction: commits at the end, rolls back on an error."""
    return _get_pool().connection()


def close_pool() -> None:
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.close()
            _pool = None
