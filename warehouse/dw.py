"""Signal Shop data-warehouse pipeline.

Commands
  refresh [--full]   extract changed rows from the operational database into raw.*,
                     run `dbt build`, and record the load batch in meta.load_batches
  status             show recent load batches and mart row counts
  dbt <args...>      run any dbt command against this project (e.g. `dbt test`)

The first refresh is always a full load. Later refreshes are incremental: they copy
products updated, and orders (with their items) created, since the previous successful
load, with a small overlap window; upserts make the overlap harmless. `--full` reloads
every raw table and rebuilds the incremental fact table from scratch.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

import psycopg
from psycopg import sql

HERE = Path(__file__).resolve().parent
DBT_DIR = HERE / "dbt"
TARGET_PATH = Path(os.environ.get("DBT_TARGET_PATH", DBT_DIR / "target"))
OVERLAP = "5 minutes"  # re-read window that covers transactions committing late
LOCK_KEY = 726101  # advisory lock that prevents two refreshes running at once

# Columns copied from the operational database, per raw table.
RAW_TABLES: dict[str, list[tuple[str, str]]] = {
    "categories": [
        ("id", "integer"), ("name", "varchar(80)"), ("slug", "varchar(80)"),
        ("data_source", "varchar(30)"), ("source_category_name", "varchar(80)"),
    ],
    "products": [
        ("id", "integer"), ("category_id", "integer"), ("name", "varchar(160)"),
        ("description", "text"), ("price", "numeric(12,2)"), ("stock", "integer"),
        ("active", "boolean"), ("rating", "numeric(2,1)"), ("tags", "text[]"),
        ("currency", "varchar(3)"), ("data_source", "varchar(30)"),
        ("source_id", "varchar(32)"), ("synthetic_catalog", "boolean"),
        ("created_at", "timestamptz"), ("updated_at", "timestamptz"),
    ],
    "orders": [
        ("id", "bigint"), ("order_number", "text"), ("status", "varchar(30)"),
        ("currency", "varchar(3)"), ("subtotal", "numeric(12,2)"),
        ("shipping_total", "numeric(12,2)"), ("total", "numeric(12,2)"),
        ("created_at", "timestamptz"), ("purchased_at", "timestamp"),
        ("data_source", "varchar(30)"), ("source_id", "varchar(32)"),
        ("customer_id", "varchar(32)"),
    ],
    "order_items": [
        ("id", "bigint"), ("order_id", "bigint"), ("product_id", "integer"),
        ("product_name", "varchar(160)"), ("quantity", "integer"),
        ("unit_price", "numeric(12,2)"), ("freight_value", "numeric(12,2)"),
        ("seller_id", "varchar(32)"),
    ],
}


def connect(prefix: str, defaults: dict[str, str], **kwargs) -> psycopg.Connection:
    env = lambda key: os.environ.get(f"{prefix}_{key}", defaults[key])  # noqa: E731
    return psycopg.connect(host=env("HOST"), port=env("PORT"), dbname=env("DBNAME"),
                           user=env("USER"), password=env("PASSWORD"), **kwargs)


def source_conn(**kw):
    return connect("SOURCE", {"HOST": "localhost", "PORT": "5432", "DBNAME": "signal_shop",
                              "USER": "postgres", "PASSWORD": "postgres"}, **kw)


def dw_conn(**kw):
    return connect("DW", {"HOST": "localhost", "PORT": "5433", "DBNAME": "signal_dw",
                          "USER": "postgres", "PASSWORD": "postgres"}, **kw)


def ensure_schema(dw: psycopg.Connection) -> None:
    with dw.cursor() as cur:
        cur.execute("CREATE SCHEMA IF NOT EXISTS raw")
        cur.execute("CREATE SCHEMA IF NOT EXISTS meta")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS meta.load_batches (
              batch_id           BIGSERIAL PRIMARY KEY,
              mode               TEXT NOT NULL CHECK (mode IN ('full', 'incremental')),
              status             TEXT NOT NULL CHECK (status IN ('running', 'success', 'failed', 'aborted')),
              started_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
              finished_at        TIMESTAMPTZ,
              source_snapshot_at TIMESTAMPTZ,
              extract_from       TIMESTAMPTZ,
              rows_extracted     JSONB,
              quality_report     JSONB,
              error              TEXT
            )""")
        for table, cols in RAW_TABLES.items():
            col_defs = sql.SQL(", ").join(
                sql.SQL("{} {}").format(sql.Identifier(c), sql.SQL(t)) for c, t in cols)
            cur.execute(sql.SQL("""
                CREATE TABLE IF NOT EXISTS raw.{t} ({cols}, _batch_id BIGINT NOT NULL,
                  _loaded_at TIMESTAMPTZ NOT NULL, PRIMARY KEY (id))""").format(
                t=sql.Identifier(table), cols=col_defs))
    dw.commit()


def extract_filter(table: str, since) -> sql.Composable | None:
    """WHERE clause selecting the rows to copy; None means copy the whole table."""
    if since is None or table == "categories":
        return None
    window = sql.SQL("{} - interval {}").format(sql.Literal(since), sql.Literal(OVERLAP))
    if table == "products":
        return sql.SQL("updated_at > ") + window
    if table == "orders":
        return sql.SQL("created_at > ") + window
    # Items are written in the same transaction as their order and never change.
    return sql.SQL("order_id IN (SELECT id FROM public.orders WHERE created_at > ") + window + sql.SQL(")")


def copy_table(src_cur, dw_cur, table: str, where, batch_id: int) -> int:
    cols = [c for c, _ in RAW_TABLES[table]]
    col_list = sql.SQL(", ").join(map(sql.Identifier, cols))
    select = sql.SQL("SELECT {} FROM public.{}").format(col_list, sql.Identifier(table))
    if where is not None:
        select += sql.SQL(" WHERE ") + where
    tmp = sql.Identifier(f"tmp_{table}")
    dw_cur.execute(sql.SQL("CREATE TEMP TABLE {} ({}) ON COMMIT DROP").format(
        tmp, sql.SQL(", ").join(sql.SQL("{} {}").format(sql.Identifier(c), sql.SQL(t))
                                for c, t in RAW_TABLES[table])))
    with src_cur.copy(sql.SQL("COPY ({}) TO STDOUT").format(select)) as out, \
            dw_cur.copy(sql.SQL("COPY {} ({}) FROM STDIN").format(tmp, col_list)) as inn:
        for chunk in out:
            inn.write(chunk)
    updates = sql.SQL(", ").join(
        sql.SQL("{c} = EXCLUDED.{c}").format(c=sql.Identifier(c))
        for c in cols[1:] + ["_batch_id", "_loaded_at"])
    dw_cur.execute(sql.SQL("""
        INSERT INTO raw.{t} ({cols}, _batch_id, _loaded_at)
        SELECT {cols}, {batch}, clock_timestamp() FROM {tmp}
        ON CONFLICT (id) DO UPDATE SET {updates}""").format(
        t=sql.Identifier(table), cols=col_list, batch=sql.Literal(batch_id), tmp=tmp,
        updates=updates))
    return dw_cur.rowcount


def run_dbt(args: list[str]) -> int:
    cmd = ["dbt", *args, "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR)]
    print("$", " ".join(cmd), flush=True)
    return subprocess.call(cmd)


def quality_report() -> dict:
    """Summarise dbt's run_results.json: counts per node type/status and every problem."""
    path = TARGET_PATH / "run_results.json"
    if not path.exists():
        return {"error": "run_results.json not found"}
    results = json.loads(path.read_text())["results"]
    counts = Counter(f"{r['unique_id'].split('.')[0]}:{r['status']}" for r in results)
    problems = [
        {"node": r["unique_id"], "status": r["status"], "failures": r.get("failures"),
         "message": (r.get("message") or "")[:300]}
        for r in results if r["status"] in ("error", "fail", "warn")
    ]
    # Models not rebuilt because an upstream check failed; they keep the last good load.
    skipped = sorted(r["unique_id"].split(".")[-1] for r in results
                     if r["status"] == "skipped" and r["unique_id"].startswith("model."))
    return {"counts": dict(sorted(counts.items())), "problems": problems, "skipped_models": skipped}


def refresh(full: bool) -> int:
    lock = dw_conn(autocommit=True)
    if not lock.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,)).fetchone()[0]:
        print("Another warehouse refresh is running; try again later.", file=sys.stderr)
        return 2
    with dw_conn() as dw:
        ensure_schema(dw)
        dw.execute("UPDATE meta.load_batches SET status = 'aborted', finished_at = now(), "
                   "error = 'interrupted before completion' WHERE status = 'running'")
        last = dw.execute("SELECT source_snapshot_at FROM meta.load_batches WHERE status = 'success' "
                          "ORDER BY batch_id DESC LIMIT 1").fetchone()
        since = None if (full or last is None) else last[0]
        mode = "full" if since is None else "incremental"
        batch_id = dw.execute("INSERT INTO meta.load_batches (mode, status, extract_from) "
                              "VALUES (%s, 'running', %s) RETURNING batch_id", (mode, since)).fetchone()[0]
        dw.commit()
        print(f"Batch {batch_id}: {mode} load" + (f" of changes since {since}" if since else ""), flush=True)

        try:
            # One repeatable-read transaction gives a consistent snapshot of all source tables.
            with source_conn() as src:
                src.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
                src.read_only = True
                with src.cursor() as sc, dw.cursor() as dc:
                    snapshot_at = sc.execute("SELECT now()").fetchone()[0]
                    if mode == "full":
                        dc.execute("TRUNCATE " + ", ".join(f"raw.{t}" for t in RAW_TABLES))
                    rows = {t: copy_table(sc, dc, t, extract_filter(t, since), batch_id)
                            for t in RAW_TABLES}
                    dc.execute("UPDATE meta.load_batches SET source_snapshot_at = %s, rows_extracted = %s "
                               "WHERE batch_id = %s", (snapshot_at, json.dumps(rows), batch_id))
            dw.commit()
            print(f"Extracted rows: {rows}", flush=True)
        except Exception as exc:  # extraction failed: nothing was committed to raw.*
            dw.rollback()
            dw.execute("UPDATE meta.load_batches SET status = 'failed', finished_at = now(), error = %s "
                       "WHERE batch_id = %s", (f"extract: {exc}", batch_id))
            dw.commit()
            raise

        code = run_dbt(["build"] + (["--full-refresh"] if mode == "full" else []))
        report = quality_report()
        status = "success" if code == 0 else "failed"
        dw.execute("UPDATE meta.load_batches SET status = %s, finished_at = now(), quality_report = %s, "
                   "error = %s WHERE batch_id = %s",
                   (status, json.dumps(report), None if code == 0 else "dbt build failed; see quality_report",
                    batch_id))
        dw.commit()
    print(f"Batch {batch_id}: {status.upper()}  {report.get('counts')}")
    if status != "success":
        print("Problems:", json.dumps(report.get("problems"), indent=2))
        print("Not rebuilt (kept last good load):", ", ".join(report.get("skipped_models", [])) or "-")
        print("The watermark was not advanced; fix the source data and run the refresh again.")
    return 0 if status == "success" else 1


def status() -> int:
    with dw_conn() as dw:
        ensure_schema(dw)
        print("Recent load batches:")
        for row in dw.execute("""SELECT batch_id, mode, status, started_at::timestamp(0),
                                         finished_at - started_at, rows_extracted
                                  FROM meta.load_batches ORDER BY batch_id DESC LIMIT 10"""):
            print("  ", *row)
        print("Mart row counts:")
        tables = dw.execute("""SELECT table_schema, table_name FROM information_schema.tables
                               WHERE table_schema IN ('core', 'marts') ORDER BY 1, 2""").fetchall()
        for schema, name in tables:
            n = dw.execute(sql.SQL("SELECT count(*) FROM {}.{}").format(
                sql.Identifier(schema), sql.Identifier(name))).fetchone()[0]
            print(f"   {schema}.{name}: {n}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("refresh", help="extract, transform and validate (one load batch)")
    r.add_argument("--full", action="store_true", help="reload everything instead of changes only")
    sub.add_parser("status", help="show recent batches and table sizes")
    d = sub.add_parser("dbt", help="run a dbt command against this project")
    d.add_argument("args", nargs=argparse.REMAINDER)
    a = parser.parse_args()
    if a.command == "refresh":
        return refresh(a.full)
    if a.command == "status":
        return status()
    return run_dbt(a.args)


if __name__ == "__main__":
    sys.exit(main())
