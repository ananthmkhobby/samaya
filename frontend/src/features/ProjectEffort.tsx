import {useEffect, useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {get} from '../api/client';
import {Banner, Card, Empty, Field, PageHeader, Skeleton, Stat} from '../components/kit';
import {addDays, fmtDate, fmtHM, mondayOf} from '../util';

type Proj = {id: string; code: string; name: string; status: string; budget_minutes: number | null};

export function ProjectEffortPage() {
  const projects = useQuery({queryKey: ['my-projects'], queryFn: () => get<{results: Proj[]}>('/reports/my-projects/')});
  const [pid, setPid] = useState('');
  const [from, setFrom] = useState(addDays(mondayOf(), -28)); const [to, setTo] = useState(addDays(mondayOf(), 6));
  const [basis, setBasis] = useState('approved');
  const list = projects.data?.results ?? [];
  useEffect(() => { if (!pid && list.length) setPid(list[0]!.id); }, [list, pid]);
  const qs = new URLSearchParams({project_id: pid, from, to, basis}).toString();
  const q = useQuery({queryKey: ['project-effort', qs], queryFn: () => get<any>(`/reports/project-effort/?${qs}`), enabled: !!pid, retry: false});
  const d = q.data;
  const maxPerson = Math.max(1, ...(d?.by_person ?? []).map((r: any) => r.minutes));
  const maxWeek = Math.max(1, ...(d?.by_week ?? []).map((r: any) => r.minutes));
  const used = d?.budget_used == null ? null : Math.round(d.budget_used * 1000) / 10;
  return (
    <><PageHeader title="Project effort" subtitle="Hours booked to a project you own: by person, task and week. You see only the hours on that project." />
      {projects.isLoading ? <Skeleton rows={4} /> : !list.length ? <Card><Empty icon="chart" title="No projects to review">Projects you own appear here. Ask an administrator to make you the owner of a project.</Empty></Card> : <>
        <Card><div className="toolbar" style={{margin: 0}}>
          <Field label="Project"><select value={pid} onChange={(e) => setPid(e.target.value)}>{list.map((p) => <option key={p.id} value={p.id}>{p.code} · {p.name}</option>)}</select></Field>
          <Field label="From"><input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
          <Field label="To"><input type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} /></Field>
          <Field label="Hours counted" hint="Drafts are never shown."><select value={basis} onChange={(e) => setBasis(e.target.value)}>
            <option value="approved">Approved only</option><option value="submitted">Submitted + approved</option></select></Field></div></Card>
        {q.isLoading ? <Skeleton rows={6} /> : q.error ? <Banner kind="error">{(q.error as Error).message}</Banner> : d && <>
          <div className="stats">
            <Stat label="Effort in range" value={fmtHM(d.total_minutes)} />
            <Stat label="People" value={d.people} />
            <Stat label="Awaiting approval" value={fmtHM(d.awaiting_approval_minutes)} />
            <Stat label="Budget used" value={used == null ? 'None set' : `${used}%`} />
          </div>
          {used != null && <Card><div className="bar" role="progressbar" aria-label="Project budget used" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.min(100, used)}>
            <i style={{width: `${Math.min(100, used)}%`}} /></div>
            <p className="muted small" style={{margin: '8px 0 0'}}>{fmtHM(d.booked_to_date_minutes)} booked to date of {fmtHM(d.project.budget_minutes)} budget{used > 100 ? ' · over budget' : ''}.</p></Card>}
          {d.no_data ? <Card><Empty icon="chart" title="No hours in this range">Try a wider range, or include submitted hours.</Empty></Card> : <div className="split">
            <Card pad={false} title="By person"><div className="tablewrap"><table><thead><tr><th scope="col">Person</th><th scope="col">Share</th><th scope="col" className="num">Hours</th></tr></thead>
              <tbody>{d.by_person.map((r: any) => <tr key={r.timesheet__employee__number}><th scope="row">{r.timesheet__employee__name} <span className="muted">{r.timesheet__employee__number}</span></th>
                <td style={{minWidth: 90}}><div className="bar"><i style={{width: `${(r.minutes / maxPerson) * 100}%`}} /></div></td><td className="num">{fmtHM(r.minutes)}</td></tr>)}</tbody></table></div></Card>
            <Card pad={false} title="By task"><div className="tablewrap"><table><thead><tr><th scope="col">Task</th><th scope="col" className="num">Estimate</th><th scope="col" className="num">Booked</th></tr></thead>
              <tbody>{d.by_task.map((r: any) => <tr key={r.task_id}><th scope="row">{r.task__name}{r.task__adhoc && <span className="muted"> · ad hoc</span>}</th>
                <td className="num">{r.task__estimate_minutes ? fmtHM(r.task__estimate_minutes) : '—'}</td><td className="num">{fmtHM(r.minutes)}</td></tr>)}</tbody></table></div></Card>
          </div>}
          {!d.no_data && <Card pad={false} title="By week"><div className="tablewrap"><table><thead><tr><th scope="col">Week starting</th><th scope="col">Hours</th><th scope="col" className="num">Total</th></tr></thead>
            <tbody>{d.by_week.map((r: any) => <tr key={r.timesheet__week_start}><th scope="row">{fmtDate(r.timesheet__week_start)}</th>
              <td style={{minWidth: 120}}><div className="bar"><i style={{width: `${(r.minutes / maxWeek) * 100}%`}} /></div></td><td className="num">{fmtHM(r.minutes)}</td></tr>)}</tbody></table></div></Card>}
        </>}</>}
    </>);
}
