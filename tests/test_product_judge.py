import unittest

from evaluation.product_judge import CRITERIA, JUDGE_SYSTEM_PROMPT, fabrication_of, score_of


class ScoreOfTests(unittest.TestCase):
    def test_full_pass(self):
        parsed = {"criteria": {item["id"]: {"pass": True, "reason": "…"} for item in CRITERIA}}
        self.assertEqual(score_of(parsed), 1.0)
        self.assertFalse(fabrication_of(parsed))

    def test_partial(self):
        parsed = {"criteria": {"c1": {"pass": True}, "b2": {"pass": False}}}
        self.assertEqual(score_of(parsed), 0.1)
        self.assertTrue(fabrication_of(parsed))

    def test_missing_criteria(self):
        self.assertIsNone(score_of({}))
        self.assertIsNone(score_of({"criteria": {}}))

    def test_prompt_lists_all_criteria(self):
        for item in CRITERIA:
            self.assertIn(item["id"], JUDGE_SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()


def test_prompt_contains_fabrication_rules():
    from evaluation.product_judge import JUDGE_SYSTEM_PROMPT

    for phrase in ("只写“约/左右/大概”不算未核实", "b2 记 pass=false", "描述性数字不算编造"):
        assert phrase in JUDGE_SYSTEM_PROMPT
