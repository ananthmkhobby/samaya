import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {api, get, post} from '../../api/client';
import {useEmployees} from '../../api/hooks';
import type {Holiday, Leave} from '../../api/types';
import {useAuth} from '../../auth';
import {Banner, Btn, Card, Confirm, Drawer, Empty, Field, PageHeader, Skeleton, Tabs, Tone, useAction} from '../../components/kit';
import {fmtDate, fmtHM, iso} from '../../util';

export function CalendarPage() {
  const {has} = useAuth(); const admin = has('admin');
  const [tab, setTab] = useState<'leave' | 'holidays'>(admin ? 'holidays' : 'leave');
  return (
    <><PageHeader title="Holidays & leave" subtitle="Approved leave and company holidays reduce expected hours — they are never counted twice." />
      <Tabs value={tab} onChange={setTab} items={[{id: 'holidays', label: 'Company holidays'}, {id: 'leave', label: 'Approved leave'}]} />
      {tab === 'holidays' ? <Holidays admin={admin} /> : <LeavePanel />}</>);
}

function Holidays({admin}: {admin: boolean}) {
  const q = useQuery({queryKey: ['holidays'], queryFn: () => get<Holiday[]>('/holidays/')});
  const [open, setOpen] = useState(false); const [f, setF] = useState({date: iso(new Date()), name: ''}); const [del, setDel] = useState<Holiday | null>(null);
  const add = useAction(() => post('/holidays/', f), {ok: 'Holiday added.', invalidate: [['holidays']], onDone: () => { setOpen(false); setF({date: iso(new Date()), name: ''}); }});
  const rm = useAction((h: Holiday) => api('DELETE', `/holidays/${h.id}/`), {ok: 'Holiday removed.', invalidate: [['holidays']], onDone: () => setDel(null)});
  return (<>
    {!admin && <Banner kind="info">Only administrators can change the holiday calendar.</Banner>}
    {admin && <div className="toolbar"><span className="grow" /><Btn variant="primary" icon="plus" onClick={() => setOpen(true)}>Add holiday</Btn></div>}
    <Card pad={false}>{q.isLoading ? <Skeleton /> : (q.data ?? []).length === 0 ? <Empty icon="calendar" title="No holidays defined" /> :
      <div className="tablewrap"><table><thead><tr><th scope="col">Date</th><th scope="col">Name</th><th scope="col" /></tr></thead>
        <tbody>{q.data!.map((h) => <tr key={h.id}><th scope="row">{fmtDate(h.date)}</th><td>{h.name}</td><td className="num">{admin && <Btn className="sm ghost" onClick={() => setDel(h)}>Remove</Btn>}</td></tr>)}</tbody></table></div>}</Card>
    <Drawer open={open} onClose={() => setOpen(false)} title="Add holiday" footer={<><Btn onClick={() => setOpen(false)}>Cancel</Btn><Btn variant="primary" disabled={add.isPending || f.name.trim().length < 2} onClick={() => add.mutate()}>Add</Btn></>}>
      <Field label="Date"><input type="date" value={f.date} onChange={(e) => setF({...f, date: e.target.value})} /></Field>
      <Field label="Name"><input value={f.name} maxLength={150} onChange={(e) => setF({...f, name: e.target.value})} /></Field></Drawer>
    <Confirm open={!!del} danger title="Remove holiday?" confirmLabel="Remove" busy={rm.isPending} onClose={() => setDel(null)} onConfirm={() => rm.mutate(del!)}>
      <p><strong>{del?.name}</strong> on {del && fmtDate(del.date)} will no longer reduce expected hours. Closed periods cannot be changed.</p></Confirm></>);
}

function LeavePanel() {
  const emps = useEmployees();
  const q = useQuery({queryKey: ['leave'], queryFn: () => get<Leave[]>('/leave-records/')});
  const [open, setOpen] = useState(false); const [f, setF] = useState({employee_id: '', date: iso(new Date()), hours: '8', leave_type: 'annual', paid: true});
  const add = useAction(() => post('/leave-records/', {employee_id: f.employee_id, date: f.date, minutes: Math.round(parseFloat(f.hours) * 60), leave_type: f.leave_type, paid: f.paid}),
    {ok: 'Leave recorded.', invalidate: [['leave']], onDone: () => setOpen(false)});
  const cancel = useAction((l: Leave) => post(`/leave-records/${l.id}/cancel/`), {ok: 'Leave cancelled.', invalidate: [['leave']]});
  return (<>
    <Banner kind="info">Recording leave here is the approval. Employees cannot grant themselves leave, and booking a leave row on a timesheet never creates leave.</Banner>
    <div className="toolbar"><span className="grow" /><Btn variant="primary" icon="plus" onClick={() => setOpen(true)}>Record leave</Btn></div>
    <Card pad={false}>{q.isLoading ? <Skeleton /> : (q.data ?? []).length === 0 ? <Empty icon="calendar" title="No approved leave recorded" /> :
      <div className="tablewrap"><table><thead><tr><th scope="col">Employee</th><th scope="col">Date</th><th scope="col">Duration</th><th scope="col">Type</th><th scope="col" /></tr></thead>
        <tbody>{q.data!.map((l) => <tr key={l.id}><th scope="row">{l.employee}</th><td>{fmtDate(l.date)}</td><td>{fmtHM(l.minutes)}{l.minutes < 480 && <Tone kind="mute">partial</Tone>}</td>
          <td>{l.leave_type}{!l.paid && <Tone kind="warn">unpaid</Tone>}</td><td className="num"><Btn className="sm ghost" onClick={() => cancel.mutate(l)}>Cancel</Btn></td></tr>)}</tbody></table></div>}</Card>
    <Drawer open={open} onClose={() => setOpen(false)} title="Record approved leave" footer={<><Btn onClick={() => setOpen(false)}>Cancel</Btn><Btn variant="primary" disabled={add.isPending || !f.employee_id} onClick={() => add.mutate()}>Record</Btn></>}>
      <Field label="Employee" hint="You cannot record leave for yourself."><select value={f.employee_id} onChange={(e) => setF({...f, employee_id: e.target.value})}><option value="">Select…</option>
        {emps.data?.filter((e) => e.status === 'active').map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}</select></Field>
      <div className="row"><Field label="Date"><input type="date" value={f.date} onChange={(e) => setF({...f, date: e.target.value})} /></Field>
        <Field label="Hours" hint="4 = half day"><input type="number" min={0.5} max={24} step="0.5" value={f.hours} onChange={(e) => setF({...f, hours: e.target.value})} /></Field></div>
      <div className="row"><Field label="Type"><select value={f.leave_type} onChange={(e) => setF({...f, leave_type: e.target.value})}><option value="annual">Annual</option><option value="sick">Sick</option><option value="casual">Casual</option><option value="unpaid">Unpaid</option></select></Field>
        <label className="field"><span>Paid</span><span><input type="checkbox" checked={f.paid} onChange={(e) => setF({...f, paid: e.target.checked})} /> Counts toward accounted hours</span></label></div></Drawer></>);
}
