"""Local PostgreSQL audit transactions."""
from contextlib import contextmanager
import os
from pathlib import Path

import psycopg2
from psycopg2.extras import RealDictCursor, register_uuid

register_uuid()


@contextmanager
def transaction(readonly=False):
    connection = psycopg2.connect(
        host=os.getenv("FG_DB_HOST", "127.0.0.1"),
        port=os.getenv("FG_DB_PORT", "5432"),
        dbname=os.getenv("POSTGRES_DB", "fraudguard"),
        user=os.getenv("POSTGRES_USER", "fraudguard"),
        password=os.environ["POSTGRES_PASSWORD"],
        connect_timeout=5, cursor_factory=RealDictCursor,
        options="-c timezone=UTC -c statement_timeout=8000"
    )
    try:
        connection.set_session(readonly=readonly)
        with connection, connection.cursor() as cursor:
            yield cursor
    finally:
        connection.close()


def initialize():
    with transaction() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(670022199)")
        cursor.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
