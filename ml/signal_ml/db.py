"""Database connections: the warehouse (read) and the operational database (artefacts)."""
from __future__ import annotations

import os
from collections.abc import Iterable, Sequence

import psycopg

DEFAULTS = {
    # Operational database: rec_* artefact tables, read by the API.
    "APP": {"HOST": "localhost", "PORT": "5432", "DBNAME": "signal_shop"},
    # Data warehouse: marts used for training and evaluation.
    "DW": {"HOST": "localhost", "PORT": "5433", "DBNAME": "signal_dw"},
}


def connect(prefix: str) -> psycopg.Connection:
    d = DEFAULTS[prefix]
    env = lambda key: os.environ.get(f"{prefix}_{key}", d.get(key, "postgres"))  # noqa: E731
    return psycopg.connect(host=env("HOST"), port=env("PORT"), dbname=env("DBNAME"),
                           user=env("USER"), password=env("PASSWORD"))


def copy_rows(conn: psycopg.Connection, table: str, columns: Sequence[str],
              rows: Iterable[Sequence]) -> int:
    """Bulk insert with COPY; returns the number of rows written."""
    n = 0
    with conn.cursor().copy(f"COPY {table} ({', '.join(columns)}) FROM STDIN") as cp:
        for row in rows:
            cp.write_row(row)
            n += 1
    return n
