"""Regression tests."""
import unittest

from fixwitness import planner, sqlequiv

CASES = [
    ('plant bug 1', 'plant'),
    ('witness rows for diff', 'witness'),
    ('fan-out with literal 3', 'fanout'),
    ('orders.amt (agg boundary)', 'agg_threshold'),
    ('orders.amt (expr threshold)', 'gap'),
    ('orders.amt (cast boundary)', 'gap'),
    ('orders.amt (product threshold)', 'gap'),
    ('orders.ts (timestamp boundary)', 'gap'),
    ('orders: window order disagreement', 'gap'),
    ('orders: round(amt, 2)', 'gap'),
    ('orders.amt = 10 (boundary)', 'boundary'),
    ('random #12', 'random'),
    ('join keys shared across tables', 'multiplicity'),
    ('orders: key 42 repeated with other values', 'multiplicity'),
    ('typical rows', 'base'),
    ('every table empty', 'base'),
    ('orders empty', 'base'),
    ('orders: one row', 'base'),
    ('your sample rows', 'base'),
    ('orders.amt NULL', 'null_dup'),
    ('orders: every row duplicated', 'null_dup'),
    ('orders.amt all equal', 'null_dup'),
    ('orders.status = 1 in one row', 'boundary'),
    ('something else', 'gap'),
]


class MechanismOfTest(unittest.TestCase):
    def test_rules(self):
        for label, want in CASES:
            with self.subTest(label=label):
                self.assertEqual(planner.mechanism_of(label), want)

    def test_tag_inputs_in_place(self):
        items = [sqlequiv.Input("random #1", {}), sqlequiv.Input("orders empty", {})]
        tagged = planner.tag_inputs(items)
        self.assertIs(tagged, items)
        self.assertEqual([i.mechanism for i in tagged], ["random", "base"])


if __name__ == "__main__":
    unittest.main()
