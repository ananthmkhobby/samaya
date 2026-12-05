import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {ApiError, get, post} from '../api/client';
import {useAuth} from '../auth';
import {Banner, Btn, Card, Empty, Field, PageHeader, Skeleton, Stat, Tabs, useAction} from '../components/kit';
import {addDays, fmtHM, iso, mondayOf} from '../util';

type Kind = 'effort' | 'utilisation' | 'allocations';
const pct = (v: number | null) => (v == null ? 'N/A' : `${Math.round(v * 1000) / 10}%`);

export function ReportsPage() {
  const {has} = useAuth();
  const financeOnly = has('finance') && !has('manager') && !has('admin');
  const [kind, setKind] = useState<Kind>('effort');
  const [from, setFrom] = useState(addDays(mondayOf(), -28)); const [to, setTo] = useState(addDays(mondayOf(), -1));
  const [basis, setBasis] = useState('approved');
  const params: Record<string, string> = kind === 'allocations' ? {week_start: from, basis} : {from, to, basis};
  const qs = new URLSearchParams(params).toString();
  const q = useQuery({queryKey: ['report', kind, qs], queryFn: () => get<any>(`/reports/${kind}/?${qs}`), retry: false});
  const exp = useAction(async () => {
    const job = await post<{id: string}>('/exports/', {report: kind, params});
    const res = await fetch(`/api/v1/exports/${job.id}/download/`, {credentials: 'same-origin'});
    if (!res.ok) throw new ApiError(res.status, 'download', 'Download failed');
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement('a'); a.href = url; a.download = `samaya-${kind}-${iso(new Date())}.csv`; a.click(); URL.revokeObjectURL(url);
  }, {ok: 'Export downloaded.'});
  const d = q.data;
  return (
    <><PageHeader title="Reports & exports" subtitle="Reports follow your access scope. Exports are rechecked when downloaded."
      actions={<Btn icon="download" disabled={exp.isPending || !d || d.no_data} onClick={() => exp.mutate()}>Export CSV</Btn>} />
      <Tabs value={kind} onChange={setKind} items={[{id: 'effort', label: 'Effort'}, {id: 'utilisation', label: 'Utilisation'}, {id: 'allocations', label: 'Planned vs actual'}]} />
      <Card><div className="toolbar" style={{margin: 0}}>
        <Field label={kind === 'allocations' ? 'Week starting (Monday)' : 'From'}><input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
        {kind !== 'allocations' && <Field label="To"><input type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} /></Field>}
        <Field label="Basis" hint={financeOnly ? 'Finance sees approved data only.' : undefined}>
          <select value={financeOnly ? 'approved' : basis} disabled={financeOnly} onChange={(e) => setBasis(e.target.value)}>
            <option value="approved">Approved</option><option value="submitted,approved">Submitted + approved</option><option value="draft,submitted,approved">All (incl. drafts)</option></select></Field></div></Card>
      {q.isLoading ? <Skeleton rows={6} /> : q.error ? <Banner kind="error">{(q.error as Error).message}</Banner> : d.no_data ? <Card><Empty icon="chart" title="No data for these filters">Try a wider date range or a different basis.</Empty></Card> : <>
        {kind === 'effort' && <>
          <div className="stats"><Stat label="Total effort" value={fmtHM(d.total_minutes)} /><Stat label="Distinct tasks" value={d.distinct_task_count} /></div>
          <Card pad={false}><div className="tablewrap"><table><thead><tr><th scope="col">Employee</th><th scope="col">Project</th><th scope="col" className="num">Entries</th><th scope="col" className="num">Tasks</th><th scope="col" className="num">Effort</th></tr></thead>
            <tbody>{d.rows.map((r: any, i: number) => <tr key={i}><th scope="row">{r.timesheet__employee__name} <span className="muted">{r.timesheet__employee__number}</span></th><td>{r.task__project__code ?? '—'}</td>
              <td className="num">{r.entries}</td><td className="num">{r.distinct_tasks}</td><td className="num">{fmtHM(r.minutes)}</td></tr>)}</tbody></table></div></Card>
          {d.truncated && <Banner kind="warn">Result truncated. Narrow the filters or export for the full set.</Banner>}</>}
        {kind === 'utilisation' && <>
          <div className="stats"><Stat label="Productive utilisation" value={pct(d.productive_utilisation)} /><Stat label="Billable utilisation" value={pct(d.billable_utilisation)} /></div>
          <Card pad={false}><div className="tablewrap"><table><thead><tr><th scope="col">Employee</th><th scope="col" className="num">Capacity</th><th scope="col" className="num">Productive</th><th scope="col" className="num">Billable</th><th scope="col">Utilisation</th></tr></thead>
            <tbody>{d.rows.map((r: any) => <tr key={r.employee}><th scope="row">{r.name}</th><td className="num">{fmtHM(r.capacity_minutes)}</td><td className="num">{fmtHM(r.productive_minutes)}</td><td className="num">{fmtHM(r.billable_minutes)}</td>
              <td><div className="cell-who"><div className="bar" style={{flex: 1}}><i style={{width: `${Math.min(100, (r.productive_utilisation ?? 0) * 100)}%`}} /></div><span className="small">{pct(r.productive_utilisation)}</span></div></td></tr>)}</tbody></table></div></Card></>}
        {kind === 'allocations' && <Card pad={false}><div className="tablewrap"><table><thead><tr><th scope="col">Employee</th><th scope="col">Project</th><th scope="col" className="num">Planned</th><th scope="col" className="num">Actual</th><th scope="col">Variance</th></tr></thead>
          <tbody>{d.rows.map((r: any, i: number) => { const v = r.actual_minutes - r.planned_minutes; return <tr key={i}><th scope="row">{r.employee}</th><td>{r.project}</td><td className="num">{fmtHM(r.planned_minutes)}</td><td className="num">{fmtHM(r.actual_minutes)}</td>
            <td className={v < 0 ? 'over' : ''}>{v === 0 ? '—' : `${v > 0 ? '▲ +' : '▼ −'}${fmtHM(Math.abs(v))}`}</td></tr>; })}</tbody></table></div></Card>}</>}
    </>);
}
