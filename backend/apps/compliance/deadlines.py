"""Leave-aware deadline engine (REQUIREMENTS §7, §13 LV-03). Pure of side effects; reads calendar/leave only."""
import datetime
from zoneinfo import ZoneInfo

from apps.workcal.calc import WORKDAYS
from apps.workcal.models import Holiday, LeaveRecord


def org_tz(org):
    return ZoneInfo(org.timezone)


def _at(org, day, t=None):
    return datetime.datetime.combine(day, t or org.deadline_time, tzinfo=org_tz(org))


class Availability:
    """Working-day oracle for one employee over a window (loaded in 2 queries)."""
    def __init__(self, employee, start, days=60):
        end = start + datetime.timedelta(days=days)
        self.emp = employee
        self.per_day = employee.weekly_minutes // len(WORKDAYS)
        self.holidays = set(Holiday.objects.filter(organisation_id=employee.organisation_id, date__gte=start, date__lt=end)
                            .values_list("date", flat=True))
        self.leave = {d: m for d, m in LeaveRecord.objects.filter(employee=employee, status=LeaveRecord.APPROVED, date__gte=start,
                                                                  date__lt=end).values_list("date", "minutes")}

    def working(self, d) -> bool:
        e = self.emp
        if d.weekday() not in WORKDAYS or d < e.joining_date or (e.contract_end_date and d > e.contract_end_date):
            return False
        if d in self.holidays:
            return False
        return self.leave.get(d, 0) < self.per_day          # full-day approved leave is not a working day

    def on_leave(self, d) -> bool:
        return d in self.leave or d in self.holidays


def nth_working_day_from(av: Availability, after: datetime.date, n: int, inclusive=False) -> datetime.date:
    """Nth working day counting from `after` (exclusive unless inclusive). Return day is day one. Bounded loop."""
    d = after if inclusive else after + datetime.timedelta(days=1)
    count = 0
    for _ in range(120):
        if av.working(d):
            count += 1
            if count >= n:
                return d
        d += datetime.timedelta(days=1)
    return d


def deadlines(employee, week_start, av: Availability | None = None):
    """(original, effective) timezone-aware datetimes."""
    org = employee.organisation
    av = av or Availability(employee, week_start)
    base_day = week_start + datetime.timedelta(days=org.deadline_weekday)
    original = _at(org, base_day)
    if av.working(base_day):
        return original, original
    eff_day = nth_working_day_from(av, base_day, max(org.grace_working_days, 1))
    return original, _at(org, eff_day)


def correction_deadline(employee, from_dt: datetime.datetime, av: Availability | None = None):
    org = employee.organisation
    local = from_dt.astimezone(org_tz(org)).date()
    av = av or Availability(employee, local)
    return _at(org, nth_working_day_from(av, local, max(org.correction_working_days, 1)))


def in_quiet_hours(org, now) -> bool:
    t = now.astimezone(org_tz(org)).time()
    s, e = org.quiet_start, org.quiet_end
    return (t >= s or t < e) if s > e else (s <= t < e)
