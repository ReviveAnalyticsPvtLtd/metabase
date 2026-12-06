import unittest
from types import SimpleNamespace

from roi_model import compare_modeled_freight


def plan(orders):
    return {
        "source_policy": "service_first_fallback",
        "outcomes": [
            SimpleNamespace(order_id=order, proposed_on_time_units=units, freight_cost_inr=cost)
            for order, units, cost in orders
        ],
    }


class FreightComparisonTest(unittest.TestCase):
    def test_equal_service_reports_signed_difference_to_the_paise(self):
        baseline = plan([("A", 10, 15.23)])
        optimized = plan([("A", 10, 10.12)])
        self.assertEqual(compare_modeled_freight(baseline, optimized)["modeled_savings_inr"], 5.11)
        self.assertEqual(compare_modeled_freight(optimized, baseline)["modeled_savings_inr"], -5.11)

    def test_equal_total_with_shifted_service_does_not_report_savings(self):
        baseline = plan([("A", 8, 25), ("B", 2, 10)])
        optimized = plan([("A", 2, 5), ("B", 8, 15)])
        self.assertIsNone(compare_modeled_freight(baseline, optimized)["modeled_savings_inr"])

    def test_zero_service_does_not_report_savings(self):
        empty = plan([("A", 0, 0)])
        self.assertIsNone(compare_modeled_freight(empty, empty)["modeled_savings_inr"])
