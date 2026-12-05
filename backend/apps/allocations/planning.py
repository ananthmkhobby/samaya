"""Planned minutes per week from an allocation, respecting effective dates and schedule (T13)."""
import datetime
from decimal import ROUND_HALF_UP, Decimal

from apps.workcal.calc import build_week


def planned_minutes(allocation, employee, week_start) -> int:
    days = build_week(employee, week_start)
    week_available = sum(d.available for d in days)
    in_range = [d for d in days if d.date in allocation.effective]
    if allocation.percent is not None:
        total = sum(Decimal(d.available) * allocation.percent / 100 for d in in_range)
    else:
        if week_available == 0:
            return 0
        total = Decimal(allocation.weekly_minutes) * sum(d.available for d in in_range) / week_available
    return int(total.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def percent_equivalent(allocation, employee) -> Decimal:
    if allocation.percent is not None:
        return allocation.percent
    return Decimal(allocation.weekly_minutes) * 100 / max(employee.weekly_minutes, 1)


def peak_load(allocs, employee, start: datetime.date, end: datetime.date | None) -> Decimal:
    """Maximum simultaneous percent load within [start, end) (end None = open) across `allocs` (sweep over boundaries)."""
    points = {start}
    for a in allocs:
        for b in (a.effective.lower, a.effective.upper):
            if b and b >= start and (end is None or b < end):
                points.add(b)
    peak = Decimal(0)
    for p in points:
        load = sum((percent_equivalent(a, employee) for a in allocs if p in a.effective), Decimal(0))
        peak = max(peak, load)
    return peak
