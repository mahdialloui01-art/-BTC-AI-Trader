import unittest
from decimal import Decimal as D

from risk_manager import (
    RISK_PER_TRADE_USD,
    MAX_PROFIT_PER_TRADE_USD,
    SymbolSpec,
    calculate_position_plan,
    can_open_new_position,
    should_close_early,
    is_demo_server,
)


class RiskManagerTests(unittest.TestCase):
    def setUp(self):
        self.spec = SymbolSpec(D("0.01"), D("0.01"), D("0.01"), D("10"), D("0.01"))

    def test_risk_never_exceeds_30_cents(self):
        plan = calculate_position_plan(
            entry=D("90000"), stop_loss=D("89999"), direction="buy", spec=self.spec
        )
        self.assertIsNotNone(plan)
        self.assertLessEqual(plan.estimated_max_loss_usd, RISK_PER_TRADE_USD)

    def test_rejects_if_broker_minimum_exceeds_risk(self):
        spec = SymbolSpec(D("0.01"), D("1"), D("0.1"), D("10"), D("0.1"))
        plan = calculate_position_plan(
            entry=D("90000"), stop_loss=D("89999"), direction="buy", spec=spec
        )
        self.assertIsNone(plan)

    def test_target_is_two_dollars_gross_before_cost_adjustment(self):
        plan = calculate_position_plan(
            entry=D("90000"), stop_loss=D("89999"), direction="sell", spec=self.spec
        )
        self.assertIsNotNone(plan)
        self.assertEqual(plan.target_gross_profit_usd, MAX_PROFIT_PER_TRADE_USD)
        self.assertLess(plan.take_profit, D("90000"))

    def test_only_one_position_at_a_time(self):
        self.assertTrue(can_open_new_position(0))
        self.assertFalse(can_open_new_position(1))

    def test_early_exit_conditions(self):
        self.assertTrue(should_close_early(
            unrealized_pnl_usd=D("0.50"),
            opposite_signal_confirmed=True,
            momentum_invalidated=False,
        ))
        self.assertTrue(should_close_early(
            unrealized_pnl_usd=D("2.00"),
            opposite_signal_confirmed=False,
            momentum_invalidated=False,
        ))
        self.assertFalse(should_close_early(
            unrealized_pnl_usd=D("0.10"),
            opposite_signal_confirmed=False,
            momentum_invalidated=False,
        ))

    def test_demo_guard(self):
        self.assertTrue(is_demo_server("XMGlobal-Demo 3"))
        self.assertFalse(is_demo_server("XMGlobal-Real 3"))


if __name__ == "__main__":
    unittest.main()
