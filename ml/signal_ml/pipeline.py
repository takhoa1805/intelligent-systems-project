"""Train, evaluate, review and publish recommendation model versions.

Artefacts go to the operational database (rec_* tables, read by the API); parameters,
metrics and files go to MLflow (experiment `signal-shop-recommender`).
"""
from __future__ import annotations

import contextlib
import csv
import json
import random
import tempfile
import time
from collections import defaultdict
from pathlib import Path

import mlflow
import numpy as np
import pandas as pd
import yaml

from . import arm, data, embeddings, registry
from .db import connect, copy_rows
from .hybrid import Recommender, popularity

HERE = Path(__file__).resolve().parent.parent
CONFIG = HERE / "config" / "experiment.yml"
REVIEWS = HERE / "reviews"
EXPERIMENT = "signal-shop-recommender"
ARTEFACT_TABLES = ("rec_rules", "rec_similar_products", "rec_popular", "rec_recommendations")


def load_config(path: Path = CONFIG) -> dict:
    return yaml.safe_load(path.read_text())


def flatten(d: dict, prefix: str = "") -> dict:
    out = {}
    for key, value in d.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict):
            out.update(flatten(value, name + "."))
        else:
            out[name] = value
    return out


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# --------------------------------------------------------------------------- train
def train(config_path: Path = CONFIG) -> str:
    cfg = load_config(config_path)
    mlflow.set_experiment(EXPERIMENT)
    app = connect("APP")
    app.autocommit = True
    vid, version = registry.create(app, cfg)
    log(f"Training {version}")
    run_id = None
    try:
        with mlflow.start_run(run_name=version) as run:
            run_id = run.info.run_id
            registry.update(app, vid, mlflow_run_id=run_id)
            mlflow.set_tag("version", version)
            mlflow.log_params(flatten(cfg))
            mlflow.log_artifact(str(config_path))
            _train(app, vid, version, cfg)
    except BaseException as exc:
        # A failed version keeps none of its artefacts. `_train` commits them together with
        # the change to `trained`, so these deletes find rows only when the failure came
        # after that commit (closing the MLflow run).
        with app.transaction():
            for table in ARTEFACT_TABLES:
                app.execute(f"delete from {table} where model_version_id = %s", [vid])
            registry.update(app, vid, status="failed", metrics={"error": str(exc)[:500]})
        if run_id:
            # The tracking server may be what failed; its tag must not hide the real error.
            with contextlib.suppress(Exception):
                mlflow.MlflowClient().set_tag(run_id, "status", "failed")
        raise
    return version


def _train(app, vid: int, version: str, cfg: dict) -> None:
    timings = {}
    t = time.perf_counter()
    # Closed straight after the read: an open transaction keeps its locks on the marts and
    # makes a warehouse refresh wait until training ends.
    with connect("DW") as dw:
        ds = data.load(dw, cfg["dataset"]["test_from"], cfg["dataset"].get("test_to"))
    timings["load"] = time.perf_counter() - t
    registry.update(app, vid, dw_batch_id=ds.batch_id, dataset=ds.stats)
    mlflow.set_tag("dw_batch_id", ds.batch_id)
    mlflow.log_params({f"data.{k}": v for k, v in ds.stats.items()})
    log(f"Dataset: batch {ds.batch_id}, {ds.stats['train_baskets']:,} training baskets "
        f"({ds.stats['train_multi_product_baskets']:,} multi-product), "
        f"{ds.stats['test_baskets']:,} test baskets")

    # ---- association rules
    a = cfg["association_rules"]
    t = time.perf_counter()
    n_train = len(ds.train)
    product_counts = arm.item_counts(ds.train)
    product_sets = arm.frequent_itemsets(ds.train, a["product_min_baskets"], a["product_max_itemset"])
    product_rules = arm.rules(product_sets, product_counts, n_train,
                              a["product_min_confidence"], a["min_lift"])
    category_of = ds.category_of()
    category_baskets = [frozenset(category_of[p] for p in b if p in category_of) for b in ds.train]
    category_counts = arm.item_counts(category_baskets)
    category_sets = arm.frequent_itemsets(category_baskets, a["category_min_baskets"],
                                          a["category_max_itemset"])
    category_rules = arm.rules(category_sets, category_counts, n_train,
                               a["category_min_confidence"], a["min_lift"])
    timings["association_rules"] = time.perf_counter() - t
    check = arm.crosscheck(category_baskets, a["category_min_baskets"],
                           a["category_max_itemset"]) if a["apriori_crosscheck"] else {}
    arm_metrics = {
        "product_itemsets": len(product_sets), "product_rules": len(product_rules),
        "product_rule_antecedents": int(product_rules.loc[product_rules.antecedent.map(len) == 1,
                                                          "antecedent"].map(tuple).nunique()),
        "category_itemsets": len(category_sets), "category_rules": len(category_rules),
        "apriori_fpgrowth_identical": check.get("identical"),
        "apriori_seconds": check.get("apriori_seconds"),
        "fpgrowth_seconds": check.get("fpgrowth_seconds"),
    }
    log(f"Rules: {len(product_rules):,} product rules from {len(product_sets):,} itemsets; "
        f"{len(category_rules):,} category rules; Apriori = FP-Growth: {check.get('identical')}")

    # ---- word embeddings
    e = cfg["embeddings"]
    t = time.perf_counter()
    corpus = [embeddings.tokenise(doc) for doc in ds.products.document]
    model = embeddings.train(corpus, e)
    vectors = embeddings.product_vectors(model, corpus, e["weighting"])
    active = ds.products.is_active.to_numpy()
    n_index, n_score = embeddings.neighbours(vectors, active, e["neighbours"])
    ids = ds.products.product_id.to_numpy()
    neighbour_ids = ids[n_index]
    timings["embeddings"] = time.perf_counter() - t
    cats = ds.products.category_id.to_numpy()
    same_category = float((cats[n_index[:, :10]] == cats[:, None]).mean())
    emb_metrics = {"vocabulary": len(model.wv), "tokens": sum(map(len, corpus)),
                   "same_category_at_10": round(same_category, 4),
                   "mean_top1_cosine": round(float(np.nanmean(n_score[:, 0])), 4)}
    log(f"Embeddings: {e['algorithm']} vocabulary {len(model.wv):,}; "
        f"{same_category:.1%} of top-10 neighbours share the category")

    # ---- popularity and fused lists
    t = time.perf_counter()
    pop_global, pop_category = popularity(product_counts, ds.products, cfg["popularity"])
    rec = Recommender(ds.products, product_rules, category_rules, neighbour_ids, n_score,
                      pop_global, pop_category, cfg["hybrid"])
    # One transaction for the artefact rows, the training metrics and the change to `trained`.
    # The MLflow copy is written before it commits, so a version is either stored and logged
    # completely or, when anything here fails, not stored at all.
    with app.transaction():
        n = {}
        n["rules"] = copy_rows(app, "rec_rules", ["model_version_id", "level", "antecedent",
                                                  "consequent", "n_baskets", "support",
                                                  "confidence", "lift"],
                               [(vid, level, r.antecedent, int(r.consequent), int(r.n_baskets),
                                 float(r.support), float(r.confidence), float(r.lift))
                                for level, frame in (("product", product_rules),
                                                     ("category", category_rules))
                                for r in frame.itertuples()])
        n["similar"] = copy_rows(app, "rec_similar_products",
                                 ["model_version_id", "product_id", "rank", "similar_product_id",
                                  "score"],
                                 ((vid, int(ids[i]), r + 1, int(neighbour_ids[i, r]),
                                   float(n_score[i, r]))
                                  for i in range(len(ids)) for r in range(n_index.shape[1])
                                  if np.isfinite(n_score[i, r])))
        n["popular"] = copy_rows(app, "rec_popular",
                                 ["model_version_id", "category_id", "rank", "product_id",
                                  "n_baskets"],
                                 [(vid, 0, r, p, c) for r, (p, c) in enumerate(pop_global, 1)] +
                                 [(vid, cat, r, p, c) for cat, items in pop_category.items()
                                  for r, (p, c) in enumerate(items, 1)])
        n["recommendations"] = copy_rows(app, "rec_recommendations",
                                         ["model_version_id", "strategy", "product_id", "rank",
                                          "recommended_product_id", "score", "source", "reason"],
                                         rec.rows(vid))
        timings["publish_rows"] = time.perf_counter() - t
        anchors = len(ids)
        hybrid_metrics = {f"anchors_with_{k}": round(v / anchors, 4)
                          for k, v in rec.coverage.items()}
        train_metrics = {"arm": arm_metrics, "embeddings": emb_metrics, "hybrid": hybrid_metrics,
                         "rows": n, "seconds": {k: round(v, 2) for k, v in timings.items()}}
        registry.update(app, vid, status="trained", metrics={"training": train_metrics})
        _log_training(ds, product_rules, category_rules, model, n_index, train_metrics,
                      e["algorithm"])
    log(f"Stored {n['recommendations']:,} recommendation rows, {n['rules']:,} rules, "
        f"{n['similar']:,} neighbours")
    log(f"{version} trained")


def _log_training(ds: data.Dataset, product_rules: pd.DataFrame, category_rules: pd.DataFrame,
                  model, neighbour_index: np.ndarray, metrics: dict, algorithm: str) -> None:
    """Training metrics and artefact files of the active MLflow run."""
    mlflow.log_metrics({k: float(v) for k, v in flatten(metrics).items()
                        if isinstance(v, (int, float)) and not isinstance(v, bool)})
    mlflow.log_param("arm.apriori_fpgrowth_identical",
                     metrics["arm"]["apriori_fpgrowth_identical"])
    ids = ds.products.product_id.to_numpy()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        product_rules.head(5000).to_csv(tmp / "product_rules.csv", index=False)
        names = dict(zip(ds.products.category_id, ds.products.category_name))
        category_rules.assign(
            antecedent=category_rules.antecedent.map(lambda a: [names[c] for c in a]),
            consequent=category_rules.consequent.map(names.get)).to_csv(
                tmp / "category_rules.csv", index=False)
        model.save(str(tmp / f"{algorithm}.model"))
        sample = [(int(ids[i]), ds.products.product_name.iat[i],
                   [ds.products.product_name.iat[j] for j in neighbour_index[i, :5]])
                  for i in range(0, len(ids), max(1, len(ids) // 25))]
        (tmp / "neighbour_sample.json").write_text(json.dumps(sample, indent=2))
        (tmp / "dataset.json").write_text(json.dumps(ds.stats, indent=2, default=str))
        mlflow.log_artifacts(str(tmp), "training")
    mlflow.set_tag("status", "trained")


# --------------------------------------------------------------------------- evaluate
def evaluate(version: str | None = None) -> dict:
    app = connect("APP")
    app.autocommit = True
    v = registry.get(app, version)
    if v["status"] not in ("trained", "evaluated"):
        raise SystemExit(f"{v['version']} is {v['status']}; only trained versions can be evaluated.")
    cfg = v["params"]
    k = cfg["evaluation"]["k"]
    with connect("DW") as dw:
        ds = data.load(dw, cfg["dataset"]["test_from"], cfg["dataset"].get("test_to"))
    if ds.batch_id != v["dw_batch_id"]:
        log(f"Note: warehouse is at batch {ds.batch_id}; {v['version']} was trained on "
            f"batch {v['dw_batch_id']}. The held-out window is the same date range.")

    lists: dict[str, dict[int, list[int]]] = defaultdict(lambda: defaultdict(list))
    with app.cursor().copy(
            "COPY (select strategy, product_id, recommended_product_id from rec_recommendations "
            f"where model_version_id = {int(v['id'])} and rank <= {int(k)} "
            "order by strategy, product_id, rank) TO STDOUT") as cp:
        for strategy, pid, rid in cp.rows():
            lists[strategy][int(pid)].append(int(rid))
    popular = [r[0] for r in app.execute(
        "select product_id from rec_popular where model_version_id = %s and category_id = 0 "
        "order by rank", [v["id"]]).fetchall()]

    def popular_for(pid: int) -> list[int]:
        return [p for p in popular if p != pid][:k]

    strategies = ["popular", "rules", "similar", "hybrid"]
    totals = {s: {"precision": 0.0, "recall": 0.0, "hit": 0} for s in strategies}
    shown = {s: set() for s in strategies}
    cases = 0
    for basket in ds.test:
        for context in basket:
            targets = basket - {context}
            cases += 1
            for s in strategies:
                recs = popular_for(context) if s == "popular" else \
                    lists[s].get(context) or popular_for(context)
                hits = len(targets.intersection(recs))
                totals[s]["precision"] += hits / k
                totals[s]["recall"] += hits / len(targets)
                totals[s]["hit"] += hits > 0
                shown[s].update(recs)
    n_active = int(ds.products.is_active.sum())
    basket = {s: {"precision": round(t["precision"] / cases, 6),
                  "recall": round(t["recall"] / cases, 6),
                  "hit_rate": round(t["hit"] / cases, 6),
                  "coverage": round(len(shown[s]) / n_active, 6)}
              for s, t in totals.items()}
    basket.update({"k": k, "cases": cases, "test_baskets": len(ds.test)})

    acc = cfg["acceptance"]
    base = basket[cfg["evaluation"]["baseline"]]
    checks = {
        "recall_vs_baseline": basket["hybrid"]["recall"] >=
                              acc["hybrid_recall_ratio_to_baseline"] * base["recall"],
        "coverage_vs_baseline": (basket["hybrid"]["coverage"] > base["coverage"])
                                if acc["hybrid_coverage_must_exceed_baseline"] else True,
    }
    registry.update(app, v["id"], status="evaluated", evaluated_at="now()",
                    metrics={"basket": basket}, acceptance={"basket": checks})
    with mlflow.start_run(run_id=v["mlflow_run_id"]):
        mlflow.log_metrics({f"basket.{s}.{m}": val for s in strategies
                            for m, val in basket[s].items()})
        mlflow.log_metrics({"basket.cases": cases})
        mlflow.log_dict({"basket": basket, "acceptance": checks}, "evaluation/basket.json")
        mlflow.set_tag("status", "evaluated")
    print(f"\nBasket completion on {cases:,} held-out cases ({len(ds.test):,} baskets), K={k}")
    print(f"{'strategy':<10}{'precision':>12}{'recall':>10}{'hit rate':>10}{'coverage':>10}")
    for s in strategies:
        m = basket[s]
        print(f"{s:<10}{m['precision']:>12.5f}{m['recall']:>10.5f}{m['hit_rate']:>10.5f}"
              f"{m['coverage']:>10.4f}")
    print(f"Acceptance (basket): {checks}")
    return basket


# --------------------------------------------------------------------------- review
def filled_judgements(sheet: Path) -> int:
    """Rows of a review sheet whose judgement cell (the last column) has been filled in."""
    if not sheet.exists():
        return 0
    with sheet.open(newline="") as f:
        return sum(1 for row in list(csv.reader(f))[1:] if row and row[-1].strip())


def review_export(version: str | None = None, force: bool = False) -> Path:
    app = connect("APP")
    v = registry.get(app, version)
    # Export and import differ by one flag. An export run by mistake must not erase the
    # judgements somebody has already typed into the sheet.
    existing = REVIEWS / f"{v['version']}-review.csv"
    done = filled_judgements(existing)
    if done and not force:
        raise SystemExit(
            f"ml/reviews/{existing.name} already holds {done} judgements; exporting again would "
            "erase them.\nImport them with `npm run ml:review -- --import`, or write a new "
            "empty sheet with `npm run ml:review -- --force`.")
    cfg = v["params"]["review"]
    vid = v["id"]
    anchors = [r[0] for r in app.execute(
        "select distinct product_id from rec_similar_products where model_version_id = %s "
        "order by product_id", [vid]).fetchall()]
    # Prefer products that were actually sold, so the sample reflects the live catalogue.
    sold = {r[0] for r in app.execute(
        "select distinct product_id from rec_popular where model_version_id = %s", [vid])}
    pool = [p for p in anchors if p in sold] or anchors
    sample = random.Random(cfg["seed"]).sample(pool, min(cfg["sample_size"], len(pool)))
    n = cfg["top_n"]
    names = dict(app.execute(
        "select p.id, p.name || ' [' || c.name || ']' from products p "
        "join categories c on c.id = p.category_id").fetchall())
    rows, key = [], []
    for anchor in sample:
        similar = [r[0] for r in app.execute(
            "select similar_product_id from rec_similar_products where model_version_id = %s "
            "and product_id = %s order by rank limit %s", [vid, anchor, n]).fetchall()]
        baseline = [r[0] for r in app.execute(
            "select p.product_id from rec_popular p join products q on q.id = %s "
            "where p.model_version_id = %s and p.category_id = q.category_id "
            "and p.product_id <> %s order by p.rank limit %s",
            [anchor, vid, anchor, n]).fetchall()]
        candidates = list(dict.fromkeys(similar + baseline))
        random.Random(anchor).shuffle(candidates)  # blind: reviewers do not see the method
        for c in candidates:
            rows.append([anchor, names.get(anchor), c, names.get(c), ""])
            key.append([anchor, c, int(c in similar), int(c in baseline)])
    REVIEWS.mkdir(exist_ok=True)
    sheet = REVIEWS / f"{v['version']}-review.csv"
    with sheet.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["anchor_id", "anchor_product", "candidate_id", "candidate_product",
                    "relevant (1 = suitable alternative, 0 = not)"])
        w.writerows(rows)
    with (REVIEWS / f"{v['version']}-key.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["anchor_id", "candidate_id", "in_similar", "in_category_baseline"])
        w.writerows(key)
    print(f"Wrote {len(rows)} judgements for {len(sample)} products to ml/reviews/{sheet.name}")
    return sheet


def review_import(version: str | None = None) -> dict:
    app = connect("APP")
    app.autocommit = True
    v = registry.get(app, version)
    sheet = pd.read_csv(REVIEWS / f"{v['version']}-review.csv")
    key = pd.read_csv(REVIEWS / f"{v['version']}-key.csv")
    sheet.columns = ["anchor_id", "anchor_product", "candidate_id", "candidate_product", "relevant"]
    if sheet.relevant.isna().any():
        missing = int(sheet.relevant.isna().sum())
        raise SystemExit(f"{missing} rows have no judgement; fill the `relevant` column with 0/1.")
    merged = key.merge(sheet[["anchor_id", "candidate_id", "relevant"]],
                       on=["anchor_id", "candidate_id"])
    n = v["params"]["review"]["top_n"]
    anchors = merged.anchor_id.nunique()
    result = {
        "similar": {"precision": round(float(merged.loc[merged.in_similar == 1, "relevant"].sum())
                                       / (anchors * n), 4)},
        "category_baseline": {"precision": round(float(
            merged.loc[merged.in_category_baseline == 1, "relevant"].sum()) / (anchors * n), 4)},
        "anchors": anchors, "top_n": n, "judgements": len(merged),
    }
    acc = v["params"]["acceptance"]
    checks = {
        "review_min_precision": result["similar"]["precision"] >= acc["review_min_precision"],
        "review_vs_category_baseline": (result["similar"]["precision"] >=
                                        result["category_baseline"]["precision"])
                                       if acc["review_must_match_category_baseline"] else True,
    }
    registry.update(app, v["id"], metrics={"review": result}, acceptance={"review": checks})
    with mlflow.start_run(run_id=v["mlflow_run_id"]):
        mlflow.log_metrics({"review.similar.precision": result["similar"]["precision"],
                            "review.category_baseline.precision":
                                result["category_baseline"]["precision"]})
        mlflow.log_artifact(str(REVIEWS / f"{v['version']}-review.csv"), "evaluation")
        mlflow.log_artifact(str(REVIEWS / f"{v['version']}-key.csv"), "evaluation")
    print(f"Review: similar precision@{n} {result['similar']['precision']:.3f}, category "
          f"baseline {result['category_baseline']['precision']:.3f}; acceptance {checks}")
    return result


# --------------------------------------------------------------------------- publish
def publish(version: str | None = None) -> None:
    app = connect("APP")
    app.autocommit = True
    v = registry.get(app, version)
    if v["status"] != "evaluated":
        raise SystemExit(f"{v['version']} is {v['status']}; run the evaluation first.")
    acc = v["acceptance"]
    if "basket" not in acc:
        raise SystemExit("Basket-completion results are missing.")
    if v["params"]["acceptance"]["review_required"] and "review" not in acc:
        raise SystemExit("The similar-product review is required: run `npm run ml:review` "
                         "(export), fill the sheet, then `npm run ml:review -- --import`.")
    checks = {**acc.get("basket", {}), **acc.get("review", {})}
    failed = [name for name, ok in checks.items() if not ok]
    status = "rejected" if failed else "published"
    registry.update(app, v["id"], status=status,
                    **({"published_at": "now()"} if not failed else {}))
    with mlflow.start_run(run_id=v["mlflow_run_id"]):
        mlflow.set_tag("status", status)
    if failed:
        print(f"{v['version']} rejected: failed {', '.join(failed)}")
    else:
        print(f"{v['version']} published. Activate it with `npm run ml:activate -- {v['version']}`.")
