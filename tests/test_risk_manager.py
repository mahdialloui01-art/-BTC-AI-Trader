import unittest
from decimal import Decimal as D

from risk_manager import (
    RISK_PER_TRADE_USD, MAX_PROFIT_PER_TRADE_USD, SymbolSpec,
    calculate_position_plan, can_open_new_position,
    max_simultaneous_positions, should_close_early, is_demo_account,
)


class RiskManagerTests(unittest.TestCase):
    def setUp(self):
        self.spec = SymbolSpec(D("0.01"), D("0.01"), D("0.01"), D("10"), D("0.01"))

    def test_risk_never_exceeds_30_cents(self):
        plan = calculate_position_plan(entry=D("90000"), stop_loss=D("89999"),
                                       direction="buy", spec=self.spec)
        self.assertIsNotNone(plan)
        self.assertLessEqual(plan.estimated_max_loss_usd, RISK_PER_TRADE_USD)

    def test_rejects_if_broker_minimum_exceeds_risk(self):
        spec = SymbolSpec(D("0.01"), D("1"), D("0.1"), D("10"), D("0.1"))
        self.assertIsNone(calculate_position_plan(entry=D("90000"), stop_loss=D("89999"),
                                                  direction="buy", spec=spec))

    def test_target_is_two_dollars_before_cost_adjustment(self):
        plan = calculate_position_plan(entry=D("90000"), stop_loss=D("90001"),
                                       direction="sell", spec=self.spec)
        self.assertIsNotNone(plan)
        self.assertEqual(plan.target_gross_profit_usd, MAX_PROFIT_PER_TRADE_USD)
        self.assertLess(plan.take_profit, D("90000"))

    def test_balance_tiers(self):
        expected = [(D("0"), 3), (D("49.99"), 3), (D("50"), 4),
                    (D("100"), 5), (D("150"), 6), (D("200"), 7),
                    (D("300"), 8), (D("500"), 10), (D("1000"), 10)]
        for balance, cap in expected:
            with self.subTest(balance=balance):
                self.assertEqual(max_simultaneous_positions(balance), cap)

    def test_position_gate_uses_balance(self):
        self.assertTrue(can_open_new_position(2, D("40")))
        self.assertFalse(can_open_new_position(3, D("40")))
        self.assertTrue(can_open_new_position(3, D("50")))
        self.assertFalse(can_open_new_position(4, D("50")))

    def test_early_exit_conditions(self):
        self.assertTrue(should_close_early(unrealized_pnl_usd=D("0.50"),
                                           opposite_signal_confirmed=True,
                                           momentum_invalidated=False))
        self.assertTrue(should_close_early(unrealized_pnl_usd=D("2.00"),
                                           opposite_signal_confirmed=False,
                                           momentum_invalidated=False))
        self.assertFalse(should_close_early(unrealized_pnl_usd=D("0.10"),
                                            opposite_signal_confirmed=False,
                                            momentum_invalidated=False))

    def test_rejects_negative_estimated_round_trip_cost(self):
        with self.assertRaises(ValueError):
            calculate_position_plan(entry=D("90000"), stop_loss=D("89999"),
                                    direction="buy", spec=self.spec,
                                    estimated_round_trip_cost_per_lot=D("-0.01"))

    def test_demo_guard_requires_exact_server_and_demo_account_mode(self):
        self.assertTrue(is_demo_account("XMGlobal-MT5 2", 0))
        self.assertTrue(is_demo_account("XMGlobal-MT5 2", "demo"))
        self.assertFalse(is_demo_account("XMGlobal-MT5 2", 2))
        self.assertFalse(is_demo_account("XMGlobal-MT5 3", 0))
        self.assertFalse(is_demo_account("XMGlobal-MT5 2", "real"))


if __name__ == "__main__":
    unittest.main()
