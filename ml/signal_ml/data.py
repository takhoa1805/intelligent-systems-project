"""Training data from the warehouse marts of the latest successful load batch."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

import warnings

import pandas as pd
import psycopg


# pandas warns about non-SQLAlchemy connections; psycopg 3 works for these reads.
warnings.filterwarnings("ignore", message="pandas only supports SQLAlchemy")


@dataclass
class Dataset:
    batch_id: int
    snapshot_at: datetime
    products: pd.DataFrame            # product_id, category_id, category_name, product_name, document, is_active
    train: list[frozenset[int]]       # product baskets before the cut-off
    test: list[frozenset[int]]        # multi-product baskets in the held-out window
    test_from: str
    stats: dict = field(default_factory=dict)

    def category_of(self) -> dict[int, int]:
        return dict(zip(self.products.product_id, self.products.category_id))


def latest_batch(dw: psycopg.Connection) -> tuple[int, datetime]:
    row = dw.execute(
        "select batch_id, source_snapshot_at from meta.load_batches "
        "where status = 'success' order by batch_id desc limit 1").fetchone()
    if row is None:
        raise SystemExit("The warehouse has no successful load. Run `npm run dw:refresh` first.")
    return row[0], row[1]


def load_products(dw: psycopg.Connection) -> pd.DataFrame:
    return pd.read_sql_query(
        """
        select t.product_id, d.category_id, t.category_name, t.product_name,
               t.full_document as document, t.is_active
        from marts.mart_product_text t
        join core.dim_product d on d.product_id = t.product_id and d.is_current
        order by t.product_id
        """, dw)


def load_baskets(dw: psycopg.Connection) -> pd.DataFrame:
    return pd.read_sql_query(
        "select order_id, purchased_at, data_source, product_ids from marts.mart_baskets", dw)


def split_baskets(baskets: pd.DataFrame, test_from: str,
                  test_to: str | None = None) -> tuple[pd.Series, pd.Series]:
    """Chronological split of the baskets frame: (train mask, test mask).

    Train: purchased before `test_from`. Test: purchased in [test_from, test_to). Baskets on
    or after `test_to` are used for neither, so orders placed later (e.g. in the storefront)
    cannot change the held-out set. Without `test_to` the test window is open-ended.
    """
    start = pd.Timestamp(test_from)
    in_train = baskets.purchased_at < start
    in_test = ~in_train
    if test_to:
        end = pd.Timestamp(test_to)
        if end <= start:
            raise SystemExit(f"dataset.test_to ({test_to}) must be later than test_from ({test_from}).")
        in_test &= baskets.purchased_at < end
    return in_train, in_test


def load(dw: psycopg.Connection, test_from: str, test_to: str | None = None) -> Dataset:
    batch_id, snapshot_at = latest_batch(dw)
    products = load_products(dw)
    baskets = load_baskets(dw)
    sets = baskets.product_ids.map(frozenset)
    in_train, in_test = split_baskets(baskets, test_from, test_to)
    train = list(sets[in_train])
    test = [s for s in sets[in_test] if len(s) > 1]
    stats = {
        "dw_batch_id": batch_id,
        "source_snapshot_at": snapshot_at.isoformat() if snapshot_at else None,
        "products": len(products),
        "active_products": int(products.is_active.sum()),
        "baskets": len(baskets),
        "train_baskets": len(train),
        "train_multi_product_baskets": sum(len(s) > 1 for s in train),
        "train_first_purchase": str(baskets.purchased_at[in_train].min()),
        "test_from": test_from,
        "test_to": str(test_to) if test_to else None,
        "test_baskets": len(test),
        "test_last_purchase": str(baskets.purchased_at[in_test].max()),
        "baskets_after_test_window": int((~in_train & ~in_test).sum()),
    }
    return Dataset(batch_id, snapshot_at, products, train, test, test_from, stats)
