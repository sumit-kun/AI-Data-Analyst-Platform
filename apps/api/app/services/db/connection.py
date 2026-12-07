import sqlite3
from contextlib import contextmanager
from typing import Iterator
import os


def ensure_parent_dir(path: str) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.exists(parent):
        os.makedirs(parent, exist_ok=True)


@contextmanager
def get_ro_connection(db_path: str) -> Iterator[sqlite3.Connection]:
    """Open a read-only SQLite connection."""
    # SQLite URI read-only mode requires absolute path normalization for reliability on Windows
    abs_path = os.path.abspath(db_path)
    uri = f"file:{abs_path.replace('\\', '/')}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def get_rw_connection(db_path: str) -> Iterator[sqlite3.Connection]:
    ensure_parent_dir(db_path)
    conn = sqlite3.connect(os.path.abspath(db_path), timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()
