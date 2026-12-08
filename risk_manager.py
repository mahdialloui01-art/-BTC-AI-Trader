"""Demo-first risk controls for BTCUSD.

This module deliberately does not send orders. An MT5 execution adapter must
supply the broker's live symbol contract specification and call these guards.
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR
from typing import Literal

RISK_PER_TRADE_USD = Decimal("0.30")
MAX_PROFIT_PER_TRADE_USD = Decimal("2.00")
MAX_SIMULTANEOUS_POSITIONS = 1
DEMO_ONLY = True
NO_MARTINGALE = True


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
    """Return a volume/SL/TP plan, or None if broker minimum breaks the risk cap.

    tick_value_per_lot is the account-currency value of one tick for one lot.
    The cost estimate is added to the stop-risk estimate and to the gross
    profit target so the requested target is approximately net of costs.
    """
    if direction not in ("buy", "sell"):
        raise ValueError("direction must be 'buy' or 'sell'")
    if min(spec.tick_size, spec.tick_value_per_lot, spec.volume_min, spec.volume_step) <= 0:
        raise ValueError("Broker symbol specification must be positive")
    if spec.volume_max < spec.volume_min or risk_usd <= 0 or target_profit_usd <= 0:
        raise ValueError("Invalid risk, target, or broker volume limits")
    distance = (entry - stop_loss) if direction == "buy" else (stop_loss - entry)
    if distance <= 0:
        raise ValueError("Stop loss must be below entry for buy and above entry for sell")

    stop_ticks = distance / spec.tick_size
    loss_per_lot = stop_ticks * spec.tick_value_per_lot + estimated_round_trip_cost_per_lot
    if loss_per_lot <= 0:
        return None
    raw_volume = risk_usd / loss_per_lot
    volume = min(_floor_to_step(raw_volume, spec.volume_step), spec.volume_max)
    if volume < spec.volume_min:
        return None

    estimated_loss = loss_per_lot * volume
    # Never round volume upward: the estimated stop loss must stay within cap.
    if estimated_loss > risk_usd:
        return None

    target_gross = target_profit_usd + estimated_round_trip_cost_per_lot * volume
    target_ticks = target_gross / (spec.tick_value_per_lot * volume)
    target_distance = target_ticks * spec.tick_size
    take_profit = entry + target_distance if direction == "buy" else entry - target_distance

    return PositionPlan(
        volume=volume,
        stop_loss=stop_loss,
        take_profit=take_profit,
        estimated_max_loss_usd=estimated_loss,
        target_gross_profit_usd=target_gross,
    )


def can_open_new_position(open_positions: int) -> bool:
    """Prevent stacking positions while retaining continuous market monitoring."""
    return open_positions < MAX_SIMULTANEOUS_POSITIONS


def should_close_early(
    *,
    unrealized_pnl_usd: Decimal,
    opposite_signal_confirmed: bool,
    momentum_invalidated: bool,
) -> bool:
    """Exit early on target, confirmed reversal, or invalidated entry thesis."""
    return (
        unrealized_pnl_usd >= MAX_PROFIT_PER_TRADE_USD
        or opposite_signal_confirmed
        or momentum_invalidated
    )


def is_demo_server(server_name: str) -> bool:
    """Fail closed unless the connected MT5 server name explicitly says Demo."""
    return "demo" in server_name.casefold()
