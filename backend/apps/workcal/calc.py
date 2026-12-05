"""Deterministic schedule/absence maths (REQUIREMENTS §5, §13). Integer minutes only.

Rules: holiday takes precedence over leave; paid absence is credited toward the accounting target;
unpaid leave reduces the target; credited absence never exceeds scheduled minutes (no double count)."""
import datetime
from dataclasses import dataclass

from .models import Holiday, LeaveRecord

WORKDAYS = (0, 1, 2, 3, 4)  # Monday..Friday (configurable per org later)


@dataclass(frozen=True)
class Day:
    date: datetime.date
    scheduled: int      # minutes the employee is scheduled to work (employment dates applied)
    credited: int       # paid holiday/leave minutes counting toward the accounting target
    unpaid: int         # unpaid leave minutes (reduce the target)

    @property
    def expected(self):   # accounting target for the day
        return self.scheduled - self.unpaid

    @property
    def available(self):  # productive capacity
        return self.scheduled - self.credited - self.unpaid


def week_days(week_start):
    return [week_start + datetime.timedelta(days=i) for i in range(7)]


def build_week(employee, week_start) -> list[Day]:
    days = week_days(week_start)
    holidays = set(Holiday.objects.filter(organisation_id=employee.organisation_id, date__in=days).values_list("date", flat=True))
    leave = {}
    for r in LeaveRecord.objects.filter(employee=employee, date__in=days, status=LeaveRecord.APPROVED):
        leave[r.date] = r
    per_day = employee.weekly_minutes // len(WORKDAYS)
    out = []
    for d in days:
        in_employment = d >= employee.joining_date and (employee.contract_end_date is None or d <= employee.contract_end_date)
        sched = per_day if (d.weekday() in WORKDAYS and in_employment) else 0
        credited = unpaid = 0
        if d in holidays:
            credited = sched                         # holiday precedence; leave on a holiday is ignored
        elif d in leave and sched:
            m = min(leave[d].minutes, sched)         # cap at scheduled minutes
            if leave[d].paid:
                credited = m
            else:
                unpaid = m
        out.append(Day(d, sched, credited, unpaid))
    return out


def summarize(days: list[Day], booked_by_day: dict, timeoff_by_day: dict | None = None) -> dict:
    """booked_by_day: date -> minutes booked. timeoff_by_day: date -> minutes of manual time-off entries (not double counted
    on days that already have credited absence)."""
    timeoff_by_day = timeoff_by_day or {}
    expected = sum(d.expected for d in days)
    credited = sum(d.credited for d in days)
    capacity = sum(d.available for d in days)
    counted = 0
    for d in days:
        b = booked_by_day.get(d.date, 0)
        if d.credited:
            b -= min(b, timeoff_by_day.get(d.date, 0))   # manual leave entry on an already-credited day adds nothing
        counted += b
    accounted = counted + credited
    return {"expected_minutes": expected, "credited_minutes": credited, "capacity_minutes": capacity,
            "booked_minutes": counted, "accounted_minutes": accounted,
            "shortage_minutes": max(0, expected - accounted), "overtime_minutes": max(0, accounted - expected)}
