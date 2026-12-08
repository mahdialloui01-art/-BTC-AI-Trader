"""Demo-first BTC risk controls; no order execution is performed here."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR
from typing import Literal

RISK_PER_TRADE_USD = Decimal("0.30")
MAX_PROFIT_PER_TRADE_USD = Decimal("2.00")
DEMO_ONLY = True
NO_MARTINGALE = True
EXPECTED_XM_SERVER = "XMGlobal-MT5 2"

POSITION_LIMIT_TIERS = (
    (Decimal("50"), 3),
    (Decimal("100"), 4),
    (Decimal("150"), 5),
    (Decimal("200"), 6),
    (Decimal("300"), 7),
    (Decimal("500"), 8),
    (None, 10),
)


def max_simultaneous_positions(account_balance_usd: Decimal) -> int:
    """Return the position cap for the current account balance."""
    if account_balance_usd < 0:
        raise ValueError("Account balance cannot be negative")
    for threshold, cap in POSITION_LIMIT_TIERS:
        if threshold is None or account_balance_usd < threshold:
            return cap
    raise AssertionError("Unreachable tier configuration")


@dataclass(frozen=True)
class SymbolSpec:
    tick_size: Decimal
    tick_value_per_lot: Decimal
    volume_min: Decimal
    volume_max: Decimal
    volume_step: Decimal


@dataclass(frozen=True)
class PositionPlan:
    volume: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    estimated_max_loss_usd: Decimal
    target_gross_profit_usd: Decimal


def _floor_to_step(value: Decimal, step: Decimal) -> Decimal:
    return (value / step).to_integral_value(rounding=ROUND_FLOOR) * step


def calculate_position_plan(
    *,
    entry: Decimal,
    stop_loss: Decimal,
    direction: Literal["buy", "sell"],
    spec: SymbolSpec,
    risk_usd: Decimal = RISK_PER_TRADE_USD,
    target_profit_usd: Decimal = MAX_PROFIT_PER_TRADE_USD,
    estimated_round_trip_cost_per_lot: Decimal = Decimal("0"),
) -> PositionPlan | None:
    """Build a volume/SL/TP plan; reject if minimum lot exceeds the risk cap."""
    if direction not in ("buy", "sell"):
        raise ValueError("direction must be 'buy' or 'sell'")
    if min(spec.tick_size, spec.tick_value_per_lot, spec.volume_min, spec.volume_step) <= 0:
        raise ValueError("Broker symbol specification must be positive")
    if spec.volume_max < spec.volume_min or risk_usd <= 0 or target_profit_usd <= 0:
        raise ValueError("Invalid risk, target, or broker volume limits")
    if estimated_round_trip_cost_per_lot < 0:
        raise ValueError("Estimated round-trip cost cannot be negative")
    distance = (entry - stop_loss) if direction == "buy" else (stop_loss - entry)
    if distance <= 0:
        raise ValueError("Stop loss must be below entry for buy and above entry for sell")

    stop_ticks = distance / spec.tick_size
    loss_per_lot = stop_ticks * spec.tick_value_per_lot + estimated_round_trip_cost_per_lot
    if loss_per_lot <= 0:
        return None
    volume = min(_floor_to_step(risk_usd / loss_per_lot, spec.volume_step), spec.volume_max)
    if volume < spec.volume_min:
        return None
    estimated_loss = loss_per_lot * volume
    if estimated_loss > risk_usd:
        return None

    target_gross = target_profit_usd + estimated_round_trip_cost_per_lot * volume
    target_ticks = target_gross / (spec.tick_value_per_lot * volume)
    target_distance = target_ticks * spec.tick_size
    take_profit = entry + target_distance if direction == "buy" else entry - target_distance
    return PositionPlan(volume, stop_loss, take_profit, estimated_loss, target_gross)


def can_open_new_position(open_positions: int, account_balance_usd: Decimal) -> bool:
    """Check current open count against the balance-based cap."""
    if open_positions < 0:
        raise ValueError("Open position count cannot be negative")
    return open_positions < max_simultaneous_positions(account_balance_usd)


def should_close_early(
    *,
    unrealized_pnl_usd: Decimal,
    opposite_signal_confirmed: bool,
    momentum_invalidated: bool,
) -> bool:
    return (
        unrealized_pnl_usd >= MAX_PROFIT_PER_TRADE_USD
        or opposite_signal_confirmed
        or momentum_invalidated
    )


def is_demo_account(server_name: str, account_trade_mode: object) -> bool:
    """Fail closed unless both the exact XM server and MT5 DEMO mode match.

    MT5 ACCOUNT_TRADE_MODE_DEMO is enum value 0. String 'demo' is accepted
    for adapters/tests that normalize the terminal enum before calling us.
    """
    server_matches = server_name.strip().casefold() == EXPECTED_XM_SERVER.casefold()
    mode_matches = account_trade_mode == 0 or (
        isinstance(account_trade_mode, str)
        and account_trade_mode.strip().casefold() == "demo"
    )
    return server_matches and mode_matches
