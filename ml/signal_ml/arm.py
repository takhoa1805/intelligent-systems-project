"""Association rule mining with FP-Growth (mlxtend), at product and category level.

Itemsets of two or more items can only occur in multi-item baskets, so FP-Growth runs on
those baskets with an absolute minimum count; single-item counts come from all baskets.
This returns exactly the itemsets (and counts) that mining every basket with the same
absolute threshold would, at a fraction of the cost. Support, confidence and lift are
then computed over all training baskets:

    support(A => c)    = n(A u {c}) / N
    confidence(A => c) = n(A u {c}) / n(A)
    lift(A => c)       = confidence(A => c) / (n({c}) / N)
"""
from __future__ import annotations

import time
import warnings
from collections import Counter
from collections.abc import Iterable

import pandas as pd
from mlxtend.frequent_patterns import apriori, fpgrowth
from mlxtend.preprocessing import TransactionEncoder

# pandas SparseDtype deprecation noise from mlxtend's sparse path.
warnings.filterwarnings("ignore", category=FutureWarning)

Itemsets = dict[frozenset[int], int]


def item_counts(baskets: Iterable[frozenset[int]]) -> Counter:
    counts: Counter = Counter()
    for basket in baskets:
        counts.update(basket)
    return counts


def frequent_itemsets(baskets: list[frozenset[int]], min_count: int, max_len: int,
                      algorithm: str = "fpgrowth") -> Itemsets:
    """Itemsets of size >= 2 occurring in at least `min_count` baskets."""
    multi = [sorted(b) for b in baskets if len(b) > 1]
    if not multi:
        return {}
    encoder = TransactionEncoder()
    matrix = encoder.fit(multi).transform(multi, sparse=True)
    # mlxtend requires string column names for sparse input.
    onehot = pd.DataFrame.sparse.from_spmatrix(matrix, columns=[str(c) for c in encoder.columns_])
    if algorithm == "apriori":
        onehot = onehot.sparse.to_dense().astype(bool)
        mine = apriori
    else:
        mine = fpgrowth
    # mlxtend takes a fraction and FP-Growth turns it back into a count with
    # ceil(min_support * n). (min_count / n) * n can land just above min_count in floating
    # point, which would raise the threshold by one basket; half a basket below it always
    # resolves to exactly min_count, for FP-Growth and Apriori alike.
    min_support = (min_count - 0.5) / len(multi)
    found = mine(onehot, min_support=min_support, use_colnames=True, max_len=max_len)
    result: Itemsets = {}
    for support, items in zip(found.support, found.itemsets):
        if len(items) > 1:
            count = round(support * len(multi))
            if count >= min_count:
                result[frozenset(int(i) for i in items)] = count
    return result


def rules(itemsets: Itemsets, singles: Counter, n_baskets: int,
          min_confidence: float, min_lift: float) -> pd.DataFrame:
    """Single-consequent rules A => c from frequent itemsets."""
    rows = []
    for itemset, count in itemsets.items():
        for consequent in itemset:
            antecedent = itemset - {consequent}
            n_antecedent = singles[next(iter(antecedent))] if len(antecedent) == 1 \
                else itemsets.get(antecedent)
            if not n_antecedent:
                continue
            confidence = count / n_antecedent
            lift = confidence / (singles[consequent] / n_baskets)
            if confidence >= min_confidence and lift >= min_lift:
                rows.append((sorted(antecedent), consequent, count, count / n_baskets,
                             confidence, lift))
    columns = ["antecedent", "consequent", "n_baskets", "support", "confidence", "lift"]
    frame = pd.DataFrame(rows, columns=columns)
    return frame.sort_values(["confidence", "lift"], ascending=False, ignore_index=True)


def crosscheck(baskets: list[frozenset[int]], min_count: int, max_len: int) -> dict:
    """Mine the same data with Apriori and FP-Growth; they must find identical itemsets."""
    timings, found = {}, {}
    for algorithm in ("apriori", "fpgrowth"):
        start = time.perf_counter()
        found[algorithm] = frequent_itemsets(baskets, min_count, max_len, algorithm)
        timings[algorithm] = time.perf_counter() - start
    return {
        "identical": found["apriori"] == found["fpgrowth"],
        "itemsets": len(found["fpgrowth"]),
        "apriori_seconds": round(timings["apriori"], 4),
        "fpgrowth_seconds": round(timings["fpgrowth"], 4),
    }
