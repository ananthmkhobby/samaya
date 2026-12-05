import {useMemo, useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {get, post} from '../../api/client';
import {useEmployees, useProjects} from '../../api/hooks';
import type {Allocation, Page} from '../../api/types';
import {Btn, Card, Drawer, Empty, Field, PageHeader, Skeleton, Tone, useAction} from '../../components/kit';
import {fmtDate, iso} from '../../util';

const blank = {employee_id: '', project_id: '', start: iso(new Date()), end: '', mode: 'percent', value: '100', override_reason: ''};

export function AllocationsPage() {
  const emps = useEmployees(); const projects = useProjects();
  const [projFilter, setProjFilter] = useState('');
  const q = useQuery({queryKey: ['allocs', projFilter], queryFn: () => get<Page<Allocation>>(`/allocations/?page_size=100${projFilter ? `&project_id=${projFilter}` : ''}`)});
  const [open, setOpen] = useState(false); const [f, setF] = useState(blank); const [endFor, setEndFor] = useState<Allocation | null>(null); const [endDate, setEndDate] = useState(iso(new Date()));
  const name = useMemo(() => new Map((emps.data ?? []).map((e) => [e.id, e.name])), [emps.data]);
  const create = useAction(() => post('/allocations/', {employee_id: f.employee_id, project_id: f.project_id, start: f.start, end: f.end || null,
    ...(f.mode === 'percent' ? {percent: f.value} : {weekly_minutes: Math.round(parseFloat(f.value) * 60)}), ...(f.override_reason ? {override_reason: f.override_reason} : {})}),
    {ok: 'Allocation saved.', invalidate: [['allocs']], onDone: () => { setOpen(false); setF(blank); }});
  const end = useAction(() => post(`/allocations/${endFor!.id}/end/`, {end: endDate}), {ok: 'Allocation ended; past allocation is unchanged.', invalidate: [['allocs']], onDone: () => setEndFor(null)});
  const lastDay = (a: Allocation) => a.end_exclusive ? iso(new Date(new Date(a.end_exclusive + 'T00:00:00').getTime() - 864e5)) : null;
  return (
    <><PageHeader title="Allocations" subtitle="Who works on what, and how much. Ending an allocation never rewrites the past."
      actions={<Btn variant="primary" icon="plus" onClick={() => setOpen(true)}>New allocation</Btn>} />
      <div className="toolbar"><select aria-label="Project" style={{width: 240}} value={projFilter} onChange={(e) => setProjFilter(e.target.value)}><option value="">All projects</option>
        {projects.data?.map((p) => <option key={p.id} value={p.id}>{p.code} – {p.name}</option>)}</select></div>
      <Card pad={false}>{q.isLoading ? <Skeleton /> : q.data!.results.length === 0 ? <Empty icon="layers" title="No allocations" /> :
        <div className="tablewrap"><table><thead><tr><th scope="col">Employee</th><th scope="col">Project</th><th scope="col">Load</th><th scope="col">From</th><th scope="col">Until</th><th scope="col" /></tr></thead>
          <tbody>{q.data!.results.map((a) => <tr key={a.id}><th scope="row">{name.get(a.employee_id) ?? '—'}</th><td>{a.project_code}</td>
            <td>{a.percent ? `${parseFloat(a.percent)}%` : a.weekly_minutes ? `${a.weekly_minutes / 60}h / week` : '—'}{a.override_reason && <Tone kind="warn">override</Tone>}</td>
            <td>{fmtDate(a.start)}</td><td>{lastDay(a) ? fmtDate(lastDay(a)!) : <Tone kind="ok">ongoing</Tone>}</td>
            <td className="num">{!a.end_exclusive && <Btn className="sm" onClick={() => setEndFor(a)}>End</Btn>}</td></tr>)}</tbody></table></div>}</Card>

      <Drawer open={open} onClose={() => setOpen(false)} title="New allocation" footer={<><Btn onClick={() => setOpen(false)}>Cancel</Btn><Btn variant="primary" disabled={create.isPending || !f.employee_id || !f.project_id || !f.value} onClick={() => create.mutate()}>Save</Btn></>}>
        <Field label="Employee"><select value={f.employee_id} onChange={(e) => setF({...f, employee_id: e.target.value})}><option value="">Select…</option>{emps.data?.filter((e) => e.status === 'active').map((e) => <option key={e.id} value={e.id}>{e.name} ({e.number})</option>)}</select></Field>
        <Field label="Project"><select value={f.project_id} onChange={(e) => setF({...f, project_id: e.target.value})}><option value="">Select…</option>{projects.data?.filter((p) => p.status === 'active').map((p) => <option key={p.id} value={p.id}>{p.code} – {p.name}</option>)}</select></Field>
        <div className="row"><Field label="Start"><input type="date" value={f.start} onChange={(e) => setF({...f, start: e.target.value})} /></Field>
          <Field label="End (optional, inclusive)"><input type="date" min={f.start} value={f.end} onChange={(e) => setF({...f, end: e.target.value})} /></Field></div>
        <div className="row"><Field label="Measured as"><select value={f.mode} onChange={(e) => setF({...f, mode: e.target.value, value: e.target.value === 'percent' ? '100' : '40'})}><option value="percent">Percent of available time</option><option value="hours">Hours per week</option></select></Field>
          <Field label={f.mode === 'percent' ? 'Percent' : 'Hours / week'}><input type="number" min={0} max={f.mode === 'percent' ? 100 : 168} step="any" value={f.value} onChange={(e) => setF({...f, value: e.target.value})} /></Field></div>
        <Field label="Override reason" hint="Only needed if this pushes the person over capacity."><input maxLength={300} value={f.override_reason} onChange={(e) => setF({...f, override_reason: e.target.value})} /></Field>
      </Drawer>
      <Drawer open={!!endFor} onClose={() => setEndFor(null)} title="End allocation" footer={<><Btn onClick={() => setEndFor(null)}>Cancel</Btn><Btn variant="danger" disabled={end.isPending} onClick={() => end.mutate()}>End allocation</Btn></>}>
        <p>{name.get(endFor?.employee_id ?? '')} on <strong>{endFor?.project_code}</strong> will stop after the date below.</p>
        <Field label="Last day"><input type="date" min={endFor?.start} value={endDate} onChange={(e) => setEndDate(e.target.value)} /></Field></Drawer></>);
}
