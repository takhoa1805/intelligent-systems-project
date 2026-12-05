"""Candidate generation and weighted reciprocal-rank fusion into served lists.

Sources per anchor product p:
  rule      product rules {p} => c, by confidence
  category  category rules cat(p) => C, expanded to popular products of C
  similar   nearest neighbours of p in the embedding space
Strategies fuse sources with   score(c) = sum_s  w_s / (k + rank_s(c)),
then fill remaining slots with globally popular products (fallback).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator

import numpy as np
import pandas as pd

STRATEGIES = {"hybrid": ("rule", "category", "similar"), "rules": ("rule", "category"),
              "similar": ("similar",)}


def popularity(counts: Counter, products: pd.DataFrame, cfg: dict):
    active = products[products.is_active]
    sold = [(int(pid), int(cat), counts[pid]) for pid, cat in
            zip(active.product_id, active.category_id) if counts[pid] > 0]
    sold.sort(key=lambda r: (-r[2], r[0]))
    global_top = [(pid, n) for pid, _, n in sold[:cfg["global_top"]]]
    by_category: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for pid, cat, n in sold:
        if len(by_category[cat]) < cfg["per_category_top"]:
            by_category[cat].append((pid, n))
    return global_top, dict(by_category)


def index_rules(rules: pd.DataFrame) -> dict[int, list[tuple]]:
    """Single-antecedent rules keyed by antecedent, best confidence first."""
    out: dict[int, list[tuple]] = defaultdict(list)
    single = rules[rules.antecedent.map(len) == 1]
    for ante, cons, n, conf, lift in zip(single.antecedent, single.consequent, single.n_baskets,
                                         single.confidence, single.lift):
        out[ante[0]].append((int(cons), int(n), float(conf), float(lift)))
    return out


class Recommender:
    def __init__(self, products: pd.DataFrame, product_rules: pd.DataFrame,
                 category_rules: pd.DataFrame, neighbour_index: np.ndarray,
                 neighbour_score: np.ndarray, popular_global, popular_by_category, cfg: dict):
        self.cfg = cfg
        self.ids = products.product_id.to_numpy()
        self.category = dict(zip(products.product_id, products.category_id))
        self.category_name = dict(zip(products.category_id, products.category_name))
        self.active = set(products.product_id[products.is_active])
        self.product_rules = index_rules(product_rules)
        self.category_rules = index_rules(category_rules)
        self.neighbour_index = neighbour_index
        self.neighbour_score = neighbour_score
        self.popular_global = popular_global
        self.popular_by_category = popular_by_category
        self.coverage = Counter()

    def sources(self, row: int) -> dict[str, list[tuple[int, str]]]:
        pid = int(self.ids[row])
        limit = self.cfg["list_length"]
        rule = [(c, f"Bought together in {n} orders (confidence {conf:.0%}, lift {lift:.0f})")
                for c, n, conf, lift in self.product_rules.get(pid, [])
                if c in self.active and c != pid][:limit]

        category = []
        anchor_cat = self.category[pid]
        for cat, _, conf, lift in self.category_rules.get(anchor_cat, []):
            popular = self.popular_by_category.get(cat, [])[:self.cfg["category_candidates"]]
            if not popular:
                continue
            top = popular[0][1]
            reason = (f"{self.category_name[anchor_cat].title()} buyers also buy "
                      f"{self.category_name[cat]} (lift {lift:.1f})")
            category += [(conf * n / top, c, reason) for c, n in popular if c != pid]
        category = [(c, reason) for _, c, reason in
                    sorted(category, key=lambda r: (-r[0], r[1]))][:limit]

        similar = [(int(c), f"Similar product text (cosine {s:.2f})")
                   for c, s in zip(self.neighbour_index[row], self.neighbour_score[row])
                   if np.isfinite(s)][:limit]
        self.coverage.update(s for s, items in
                             (("rule", rule), ("category", category), ("similar", similar)) if items)
        return {"rule": rule, "category": category, "similar": similar}

    def fuse(self, pid: int, sources: dict, names: tuple[str, ...]) -> list[tuple]:
        weights, k = self.cfg["weights"], self.cfg["rrf_k"]
        score: dict[int, float] = defaultdict(float)
        best: dict[int, tuple] = {}
        for name in names:
            for rank, (c, reason) in enumerate(sources[name], 1):
                contribution = weights[name] / (k + rank)
                score[c] += contribution
                if c not in best or contribution > best[c][0]:
                    best[c] = (contribution, name, reason)
        ranked = sorted(score, key=lambda c: (-score[c], c))[:self.cfg["list_length"]]
        out = [(c, score[c], best[c][1], best[c][2]) for c in ranked]
        seen = set(ranked) | {pid}
        for c, n in self.popular_global:
            if len(out) >= self.cfg["list_length"]:
                break
            if c not in seen:
                out.append((c, 0.0, "popular", f"Popular product ({n} orders)"))
                seen.add(c)
        return out

    def rows(self, version_id: int) -> Iterator[tuple]:
        """rec_recommendations rows for every product and strategy."""
        for row, pid in enumerate(self.ids):
            pid = int(pid)
            sources = self.sources(row)
            for strategy, names in STRATEGIES.items():
                for rank, (c, s, source, reason) in enumerate(self.fuse(pid, sources, names), 1):
                    yield (version_id, strategy, pid, rank, c, round(s, 6), source, reason[:160])
