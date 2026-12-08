import unittest
from copy import deepcopy
from app.results import aggregate_status, validate_analysis


class ResultTests(unittest.TestCase):
    def setUp(self):
        self.result = dict(model_version="test-fixture-only", quality={"gradable": True, "score": None},
                           needs_review=True, grade="no_dr", grade_probs={"no_dr": .6, "moderate": .4},
                           referable_dr=False, referable_prob=.4, dme=None, dme_prob=None, uncertainty="high")

    def test_valid_output(self):
        self.assertEqual(validate_analysis(self.result, ["no_dr", "moderate"]), self.result)

    def test_nonfinite_probabilities_and_unsupported_grades_rejected(self):
        for field, value in (("referable_prob", float("nan")), ("dme_prob", float("inf")),
                             ("dme_threshold", 1.1), ("referable_threshold", -0.01),
                             ("grade", "invented"), ("referable_dr", "false"), ("needs_review", False)):
            data = deepcopy(self.result)
            data[field] = value
            with self.assertRaises(ValueError):
                validate_analysis(data, ["no_dr", "moderate"])

    def test_ungradable_cannot_contain_disease_output(self):
        self.result["quality"]["gradable"] = False
        with self.assertRaises(ValueError):
            validate_analysis(self.result, ["no_dr", "moderate"])
        for field in ("grade", "grade_probs", "referable_dr", "referable_prob", "dme", "dme_prob", "uncertainty"):
            self.result[field] = None
        validate_analysis(self.result, ["no_dr", "moderate"])

    def test_aggregate(self):
        for states, expected in ((["queued"], "queued"), (["completed", "processing"], "processing"),
                                  (["failed", "completed"], "partially_failed"), (["failed"], "failed"),
                                  (["completed"], "completed")):
            self.assertEqual(aggregate_status(states), expected)
        with self.assertRaises(ValueError):
            aggregate_status([])


if __name__ == "__main__":
    unittest.main()
