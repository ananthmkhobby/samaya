import {useState} from 'react';
import {useQuery, useQueryClient} from '@tanstack/react-query';
import {get, post} from '../api/client';
import type {Page, Pending, Sheet} from '../api/types';
import {Avatar, Banner, Btn, Card, Drawer, Empty, Field, PageHeader, Skeleton, Tone, useAction, useToast} from '../components/kit';
import {StatusBadge} from '../components/ui';
import {dayLabel, fmtDate, fmtHM} from '../util';

export function ApprovalsPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({queryKey: ['pending'], queryFn: () => get<Page<Pending>>('/approvals/')});
  const [open, setOpen] = useState<Pending | null>(null);
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const items = q.data?.results ?? [];
  const n = Object.values(picked).filter(Boolean).length;
  const bulk = useAction(() => post<{approved: string[]; exceptions: Record<string, string>}>('/approvals/bulk-approve/',
    {items: items.filter((p) => picked[p.id]).map((p) => ({id: p.id, expected_revision: p.revision}))}), {
    onDone: (r) => { const ex = Object.keys(r.exceptions).length;
      toast(ex ? 'info' : 'ok', ex ? `${r.approved.length} approved; ${ex} skipped (changed since loaded or not allowed). Review those individually.` : `${r.approved.length} timesheet(s) approved.`);
      setPicked({}); qc.invalidateQueries({queryKey: ['pending']}); }});
  return (
    <><PageHeader title="Approvals" subtitle={q.data ? `${q.data.count} awaiting your review` : undefined}
      actions={n > 0 && <Btn variant="primary" icon="check" disabled={bulk.isPending} onClick={() => bulk.mutate()}>Approve {n} selected</Btn>} />
      <Card pad={false}>{q.isLoading ? <Skeleton /> : items.length === 0 ? <Empty icon="check" title="All caught up">Nothing is waiting for your approval.</Empty> :
        <div className="tablewrap"><table><thead><tr><th scope="col"><span className="sr">Select</span></th><th scope="col">Employee</th><th scope="col">Week of</th><th scope="col" className="hide-sm">Submitted</th><th scope="col" className="hide-sm">Flags</th><th scope="col"><span className="sr">Review</span></th></tr></thead>
          <tbody>{items.map((p) => (
            <tr key={p.id}><td><input type="checkbox" aria-label={`Select ${p.employee_name} week ${p.week_start}`} checked={!!picked[p.id]} onChange={(e) => setPicked({...picked, [p.id]: e.target.checked})} /></td>
              <th scope="row"><span className="cell-who"><Avatar name={p.employee_name} />{p.employee_name}</span></th><td>{fmtDate(p.week_start)}{p.late && <small className="show-sm late-sm">⏰ Late</small>}</td>
              <td className="muted hide-sm">{p.submitted_at ? new Date(p.submitted_at).toLocaleDateString() : ''}</td><td className="hide-sm">{p.late ? <Tone kind="warn">⏰ Late</Tone> : ''}</td>
              <td className="num"><Btn className="sm" onClick={() => setOpen(p)}>Review</Btn></td></tr>))}</tbody></table></div>}</Card>
      <p className="muted small">Bulk approval skips any sheet that changed since you loaded this list and tells you which.</p>
      {open && <Review p={open} onClose={() => setOpen(null)} />}</>);
}

function Review({p, onClose}: {p: Pending; onClose: () => void}) {
  const q = useQuery({queryKey: ['sheet-view', p.id], queryFn: () => get<Sheet>(`/timesheets/${p.id}/`)});
  const [reason, setReason] = useState(''); const [reasonErr, setReasonErr] = useState('');
  const act = useAction(async (a: 'approve' | 'return') => { await post(`/timesheets/${p.id}/${a}/`, {expected_revision: q.data!.revision, reason}); return a; },
    {ok: (a) => `${p.employee_name}'s timesheet ${a === 'return' ? 'was returned for changes' : 'approved'}.`, invalidate: [['pending']], onDone: onClose});
  const s = q.data;
  const rows = new Map<string, {label: string; by: Record<string, number>}>();
  s?.entries.forEach((e) => { const k = e.task ? `${e.task.project_code} · ${e.task.name}` : `Activity · ${e.activity?.code}`;
    const r = rows.get(k) ?? {label: k, by: {}}; r.by[e.work_date] = (r.by[e.work_date] ?? 0) + e.minutes; rows.set(k, r); });
  return (
    <Drawer open onClose={onClose} title={`${p.employee_name} · week of ${fmtDate(p.week_start)}`}
      footer={s && <><Btn disabled={act.isPending || s.status !== 'submitted'} onClick={() => { if (!reason.trim()) { setReasonErr('Please type a reason so the employee knows what to fix, then press Return again.'); return; } act.mutate('return'); }}>Return with reason</Btn>
        <Btn variant="primary" icon="check" disabled={act.isPending || s.status !== 'submitted'} onClick={() => act.mutate('approve')}>Approve</Btn></>}>
      {q.isLoading || !s ? <Skeleton /> : <>
        <div className="head-actions" style={{marginBottom: 12}}><StatusBadge status={s.status} /><span className="muted">Revision {s.revision}</span></div>
        <div className="stats"><div className="stat"><span className="stat-label">Booked</span><strong className="stat-value">{fmtHM(s.summary.booked_minutes)}</strong></div>
          <div className="stat"><span className="stat-label">Expected</span><strong className="stat-value">{fmtHM(s.summary.expected_minutes)}</strong></div></div>
        {s.summary.shortage_minutes > 0 && <Banner kind="warn">Shortage of {fmtHM(s.summary.shortage_minutes)}.</Banner>}
        {s.summary.overtime_minutes > 0 && <Banner kind="warn">Overtime of {fmtHM(s.summary.overtime_minutes)}.</Banner>}
        <div className="tablewrap"><table className="grid"><thead><tr><th scope="col">Task</th>{s.days.map((d) => <th scope="col" key={d.date}>{dayLabel(d.date)}</th>)}</tr></thead>
          <tbody>{[...rows.values()].map((r) => <tr key={r.label}><th scope="row">{r.label}</th>{s.days.map((d) => <td key={d.date} className="tot">{r.by[d.date] ? fmtHM(r.by[d.date]!) : ''}</td>)}</tr>)}</tbody></table></div>
        <div style={{marginTop: 16}}><Field label="Reason (required to return)" error={reasonErr}><input value={reason} maxLength={500} onChange={(e) => { setReason(e.target.value); setReasonErr(''); }} /></Field></div></>}
    </Drawer>);
}
