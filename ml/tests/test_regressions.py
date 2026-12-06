"""Regression tests for bugs fixed in the pipeline. They use small synthetic inputs and need
no database, warehouse or MLflow.

Run:  npm run ml:test
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from signal_ml import arm, data, embeddings, pipeline


class Tokenise(unittest.TestCase):
    def test_product_code_leaves_no_fragment(self):
        # "4fe644d7" used to leave the token "fe", which then entered the vocabulary.
        self.assertEqual(
            embeddings.tokenise("Nova Classic Decorative Artwork 4fe644d7"),
            ["nova", "classic", "decorative", "artwork"])

    def test_words_punctuation_and_hyphens(self):
        self.assertEqual(
            embeddings.tokenise("A low-profile 15W wireless charger, USB-C."),
            ["low-profile", "wireless", "charger", "usb-c"])

    def test_empty_document(self):
        self.assertEqual(embeddings.tokenise(None), [])


class SplitBaskets(unittest.TestCase):
    baskets = pd.DataFrame({"purchased_at": pd.to_datetime([
        "2018-05-31 23:59:59",   # train
        "2018-06-01 00:00:00",   # first test basket
        "2018-08-29 15:00:37",   # last delivered Olist purchase
        "2018-09-01 00:00:00",   # on the upper bound: excluded
        "2026-12-05 10:00:00",   # storefront order placed years later
    ])})

    def test_bounded_window_ignores_later_orders(self):
        in_train, in_test = data.split_baskets(self.baskets, "2018-06-01", "2018-09-01")
        self.assertEqual(in_train.tolist(), [True, False, False, False, False])
        self.assertEqual(in_test.tolist(), [False, True, True, False, False])

    def test_open_ended_window_without_test_to(self):
        in_train, in_test = data.split_baskets(self.baskets, "2018-06-01")
        self.assertEqual(in_train.tolist(), [True, False, False, False, False])
        self.assertEqual(in_test.tolist(), [False, True, True, True, True])

    def test_window_must_not_be_empty(self):
        with self.assertRaises(SystemExit):
            data.split_baskets(self.baskets, "2018-06-01", "2018-06-01")


class MinimumCount(unittest.TestCase):
    def test_itemsets_at_exactly_the_minimum_count_are_kept(self):
        # mlxtend turns the support fraction back into a count with ceil(min_support * n).
        # At n = 562, 585, 588 and 615, (5 / n) * n rounds to just above 5, which used to
        # raise FP-Growth's threshold to 6. Two frequent pairs make the FP-tree branch, as
        # real baskets do (a single-path tree skips the count check).
        m = 5
        expected = {frozenset({1, 2}): m, frozenset({5, 6}): m}
        for n in (562, 585, 588, 615, 599):
            baskets = ([frozenset({1, 2})] * m + [frozenset({5, 6})] * m
                       + [frozenset({3, 4})] * (m - 1)          # one basket short: never kept
                       + [frozenset({1000 + 2 * i, 1001 + 2 * i}) for i in range(n - 3 * m + 1)])
            self.assertEqual(len(baskets), n)
            with self.subTest(n=n):
                self.assertEqual(arm.frequent_itemsets(baskets, m, 3), expected)
                self.assertEqual(arm.frequent_itemsets(baskets, m, 3, "apriori"), expected)


class ReviewSheet(unittest.TestCase):
    header = "anchor_id,anchor_product,candidate_id,candidate_product,relevant (1 = suitable alternative, 0 = not)\n"

    def count(self, body: str | None) -> int:
        with tempfile.TemporaryDirectory() as tmp:
            sheet = Path(tmp) / "hybrid-v1-review.csv"
            if body is not None:
                sheet.write_text(self.header + body)
            return pipeline.filled_judgements(sheet)

    def test_missing_or_untouched_sheet_has_no_judgements(self):
        # Exporting again is harmless in both cases, so it needs no --force.
        self.assertEqual(self.count(None), 0)
        self.assertEqual(self.count('1,"Lamp, brass [Home]",2,Shade [Home],\n1,Lamp [Home],3,Bulb [Home],\n'), 0)

    def test_filled_cells_are_counted(self):
        # `review` without `--import` used to overwrite these with an empty sheet.
        self.assertEqual(self.count('1,"Lamp, brass [Home]",2,Shade [Home],1\n1,Lamp [Home],3,Bulb [Home],\n'
                                    '1,Lamp [Home],4,Cable [Home],0\n'), 2)


if __name__ == "__main__":
    unittest.main()
