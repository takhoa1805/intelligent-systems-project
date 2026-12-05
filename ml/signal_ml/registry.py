r"""Model-version lifecycle in rec_model_versions (operational database).

training -> trained -> evaluated -> published -> (active)
                    \-> failed       \-> rejected
"""
from __future__ import annotations

import json

import psycopg
from psycopg.types.json import Jsonb


def create(app: psycopg.Connection, params: dict) -> tuple[int, str]:
    with app.transaction():
        vid = app.execute(
            "insert into rec_model_versions (version, params) values (gen_random_uuid()::text, %s) "
            "returning id", [Jsonb(params)]).fetchone()[0]
        version = f"hybrid-v{vid}"
        app.execute("update rec_model_versions set version = %s where id = %s", [version, vid])
    return vid, version


def get(app: psycopg.Connection, version: str | None) -> dict:
    """A version by name, or the newest one when `version` is None."""
    query = ("select id, version, status, is_active, mlflow_run_id, dw_batch_id, params, dataset, "
             "metrics, acceptance from rec_model_versions ")
    row = (app.execute(query + "where version = %s", [version]) if version else
           app.execute(query + "order by id desc limit 1")).fetchone()
    if row is None:
        raise SystemExit(f"No model version {version!r}." if version else "No model versions yet.")
    keys = ["id", "version", "status", "is_active", "mlflow_run_id", "dw_batch_id", "params",
            "dataset", "metrics", "acceptance"]
    return dict(zip(keys, row))


def update(app: psycopg.Connection, vid: int, **fields) -> None:
    sets, values = [], []
    for key, value in fields.items():
        if key in ("metrics", "acceptance", "dataset"):
            # Merge into the existing JSON so evaluation and review results accumulate.
            sets.append(f"{key} = {key} || %s")
            values.append(Jsonb(value))
        elif value == "now()":
            sets.append(f"{key} = now()")
        else:
            sets.append(f"{key} = %s")
            values.append(value)
    app.execute(f"update rec_model_versions set {', '.join(sets)} where id = %s", [*values, vid])


def activate(app: psycopg.Connection, version: str) -> None:
    with app.transaction():
        v = get(app, version)
        if v["status"] != "published":
            raise SystemExit(f"{version} is {v['status']}; only published versions can be activated.")
        app.execute("update rec_model_versions set is_active = false where is_active")
        app.execute("update rec_model_versions set is_active = true, activated_at = now() "
                    "where id = %s", [v["id"]])


def deactivate(app: psycopg.Connection) -> None:
    app.execute("update rec_model_versions set is_active = false where is_active")


def delete(app: psycopg.Connection, version: str) -> None:
    v = get(app, version)
    if v["is_active"]:
        raise SystemExit(f"{version} is active; activate another version or deactivate first.")
    app.execute("delete from rec_model_versions where id = %s", [v["id"]])


def listing(app: psycopg.Connection) -> list[tuple]:
    return app.execute(
        "select version, status, is_active, dw_batch_id, created_at, "
        "metrics -> 'basket' -> 'hybrid' ->> 'recall', "
        "metrics -> 'basket' -> 'popular' ->> 'recall', "
        "metrics -> 'review' -> 'similar' ->> 'precision', "
        "metrics -> 'review' -> 'category_baseline' ->> 'precision' "
        "from rec_model_versions order by id desc limit 20").fetchall()


def pretty(value) -> str:
    return json.dumps(value, indent=2, default=str)
