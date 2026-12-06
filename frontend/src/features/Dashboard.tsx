import {useQuery} from '@tanstack/react-query';
import {Link} from 'react-router-dom';
import {get, post} from '../api/client';
import type {Page, Pending, Sheet} from '../api/types';
import {useAuth} from '../auth';
import {Btn, Card, Empty, PageHeader, Skeleton, Stat, Tone} from '../components/kit';
import {StatusBadge} from '../components/ui';
import {addDays, fmtDate, fmtHM, mondayOf} from '../util';

export function Dashboard() {
  const {me, has} = useAuth();
  const week = mondayOf();
  const sheet = useQuery({queryKey: ['sheet', week], queryFn: () => post<Sheet>('/timesheets/', {week_start: week})});
  const mgr = has('manager') || has('admin');
  const pending = useQuery({queryKey: ['pending'], enabled: mgr, queryFn: () => get<Page<Pending>>('/approvals/')});
  const team = useQuery({queryKey: ['team-dash', week], enabled: mgr, queryFn: async () => {
    const [c, u] = await Promise.all([get<any>(`/reports/compliance/?week_start=${week}`), get<any>(`/reports/utilisation/?from=${week}&to=${addDays(week, 6)}&basis=draft,submitted,approved`)]);
    return {c, u};
  }});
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
      {mgr && <TeamCard q={team} />}
    </>);
}

const STATE: Record<string, [string, string]> = {approved: ['Approved', 'ok'], awaiting_approval: ['Awaiting approval', 'warn'], draft: ['In progress', 'info'],
  not_started: ['Not started', 'mute'], overdue: ['Overdue', 'bad'], extended: ['Extended', 'info'], exempt: ['Exempt', 'mute']};

function TeamCard({q}: {q: {isLoading: boolean; error: unknown; data?: {c: any; u: any}}}) {
  if (q.isLoading) return <Card title="Team this week"><Skeleton rows={3} /></Card>;
  if (q.error || !q.data) return null;
  const {c, u} = q.data;
  if (c.no_data) return <Card title="Team this week"><Empty icon="users" title="No team members yet">Add people from Administration, People.</Empty></Card>;
  const cap = new Map<string, any>(u.rows.map((r: any) => [r.employee, r]));
  const booked = u.rows.reduce((a: number, r: any) => a + r.productive_minutes, 0), capacity = u.rows.reduce((a: number, r: any) => a + r.capacity_minutes, 0);
  const n = c.counts;
  return (
    <Card title="Team this week" actions={<Link to="/manager/team" className="btn sm">Team compliance</Link>}>
      <div className="stats" style={{marginBottom: 14}}>
        <Stat label="Submitted or approved" value={`${c.completed} / ${c.eligible}`} tone={c.completed === c.eligible ? 'good' : undefined} />
        <Stat label="Awaiting approval" value={n.awaiting_approval} tone={n.awaiting_approval ? 'warn' : 'good'} />
        <Stat label="Overdue" value={n.overdue} tone={n.overdue ? 'bad' : 'good'} />
        <Stat label="Team hours booked" value={`${fmtHM(booked)} / ${fmtHM(capacity)}`} />
      </div>
      <div className="tablewrap"><table><thead><tr><th scope="col">Person</th><th scope="col">Booked this week</th><th scope="col">Status</th></tr></thead>
        <tbody>{c.rows.slice(0, 12).map((r: any) => { const x = cap.get(r.employee); const pct = x && x.capacity_minutes ? Math.min(100, (100 * x.productive_minutes) / x.capacity_minutes) : 0;
          const [label, kind] = STATE[r.state] ?? [r.state, 'mute']; return (
          <tr key={r.employee_id}><th scope="row">{r.name}</th>
            <td style={{minWidth: 140}}><div className="cell-who"><div className="bar" style={{flex: 1}}><i style={{width: `${pct}%`}} /></div><span className="small">{fmtHM(x?.productive_minutes ?? 0)} / {fmtHM(x?.capacity_minutes ?? 0)}</span></div></td>
            <td><Tone kind={kind as any}>{label}</Tone>{r.late && <span className="muted small"> · late</span>}</td></tr>); })}</tbody></table></div>
      {c.rows.length > 12 && <p className="muted small" style={{margin: '8px 0 0'}}>Showing 12 of {c.rows.length}. See Team compliance for everyone.</p>}
    </Card>);
}
