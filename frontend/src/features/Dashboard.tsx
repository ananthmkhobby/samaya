import {useQuery} from '@tanstack/react-query';
import {Link} from 'react-router-dom';
import {get, post} from '../api/client';
import type {Page, Pending, Sheet} from '../api/types';
import {useAuth} from '../auth';
import {Btn, Card, Empty, PageHeader, Skeleton, Stat} from '../components/kit';
import {StatusBadge} from '../components/ui';
import {fmtDate, fmtHM, mondayOf} from '../util';

export function Dashboard() {
  const {me, has} = useAuth();
  const week = mondayOf();
  const sheet = useQuery({queryKey: ['sheet', week], queryFn: () => post<Sheet>('/timesheets/', {week_start: week})});
  const mgr = has('manager') || has('admin');
  const pending = useQuery({queryKey: ['pending'], enabled: mgr, queryFn: () => get<Page<Pending>>('/approvals/')});
  const s = sheet.data;
  const hour = new Date().getHours();
  return (
    <>
      <PageHeader title={`${hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'}, ${me?.name?.split(' ')[0] ?? 'there'}`}
        subtitle={`Week of ${fmtDate(week)}`} actions={<Link className="btn primary" to="/me/timesheet">Open timesheet</Link>} />
      {sheet.isLoading ? <Skeleton /> : s && <>
        <div className="stats">
          <Stat label="Status" value={<StatusBadge status={s.status} />} />
          <Stat label="Expected" value={fmtHM(s.summary.expected_minutes)} hint="after leave and holidays" />
          <Stat label="Booked" value={fmtHM(s.summary.booked_minutes)} tone={s.summary.shortage_minutes === 0 ? 'good' : undefined} />
          <Stat label="Shortage" value={fmtHM(Math.max(0, s.summary.expected_minutes - s.summary.booked_minutes))} tone={s.summary.shortage_minutes > 0 ? 'warn' : 'good'} />
        </div>
        <Card title="This week at a glance">
          <div className="bar" style={{height: 12}} role="progressbar" aria-label="Hours booked this week" aria-valuemin={0} aria-valuemax={100}
            aria-valuenow={Math.min(100, Math.round(100 * s.summary.booked_minutes / Math.max(1, s.summary.expected_minutes)))}>
            <i style={{width: `${Math.min(100, 100 * s.summary.booked_minutes / Math.max(1, s.summary.expected_minutes))}%`}} /></div>
          <p className="muted small" style={{marginTop: 10}}>{fmtHM(s.summary.booked_minutes)} of {fmtHM(s.summary.expected_minutes)} booked.
            {s.editable ? ' Remember to submit before the deadline.' : ' Nothing more to do this week.'}</p>
        </Card></>}
      {mgr && <Card title="Waiting for your approval" actions={<Link to="/manager/approvals" className="btn sm">Open approvals</Link>}>
        {pending.isLoading ? <Skeleton rows={2} /> : (pending.data?.count ?? 0) === 0 ? <Empty icon="check" title="All caught up">No timesheets are waiting for you.</Empty>
          : <p><strong>{pending.data!.count}</strong> timesheet{pending.data!.count === 1 ? '' : 's'} awaiting review. <Btn variant="ghost" onClick={() => location.assign('/manager/approvals')}>Review now</Btn></p>}
      </Card>}
    </>);
}
