import {useEffect, useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {api, get, post} from '../../api/client';
import {useOrgUnits} from '../../api/hooks';
import type {OrgUnit, Policy} from '../../api/types';
import {Banner, Btn, Card, Drawer, Empty, Field, PageHeader, Skeleton, Tabs, Tone, useAction} from '../../components/kit';
import {addDays, fmtDate, mondayOf} from '../../util';

export function OrganisationPage() {
  const [tab, setTab] = useState<'policy' | 'units' | 'periods'>('policy');
  return (
    <><PageHeader title="Organisation & policy" subtitle="Timesheet rules, department structure and period close." />
      <Tabs value={tab} onChange={setTab} items={[{id: 'policy', label: 'Timesheet policy'}, {id: 'units', label: 'Departments'}, {id: 'periods', label: 'Period close'}]} />
      {tab === 'policy' ? <PolicyPanel /> : tab === 'units' ? <Units /> : <Periods />}</>);
}

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
function PolicyPanel() {
  const q = useQuery({queryKey: ['policy'], queryFn: () => get<Policy>('/organisation/')});
  const [f, setF] = useState<Policy | null>(null);
  useEffect(() => { if (q.data) setF(q.data); }, [q.data]);
  const save = useAction(() => api<Policy>('PATCH', '/organisation/', {name: f!.name, timezone: f!.timezone, deadline_weekday: +f!.deadline_weekday, deadline_time: f!.deadline_time,
    grace_working_days: +f!.grace_working_days, shortage_policy: f!.shortage_policy, overtime_policy: f!.overtime_policy, correction_working_days: +f!.correction_working_days,
    daily_limit_minutes: Math.round(+f!.daily_limit_minutes)}), {ok: 'Policy saved (new version).', invalidate: [['policy']]});
  if (!f) return <Skeleton rows={6} />;
  const set = (k: keyof Policy, v: string | number) => setF({...f, [k]: v});
  return (
    <Card title={`Policy version ${f.policy_version}`} actions={<Btn variant="primary" disabled={save.isPending} onClick={() => save.mutate()}>Save changes</Btn>}>
      <Banner kind="info">Changes apply to future deadlines and validation. Already-submitted weeks keep the deadline they were issued with.</Banner>
      <div className="row"><Field label="Organisation name"><input value={f.name} onChange={(e) => set('name', e.target.value)} /></Field>
        <Field label="Timezone (IANA)" hint="e.g. Asia/Kolkata, Europe/London"><input value={f.timezone} onChange={(e) => set('timezone', e.target.value)} /></Field></div>
      <div className="row"><Field label="Submission deadline day"><select value={f.deadline_weekday} onChange={(e) => set('deadline_weekday', +e.target.value)}>{DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></Field>
        <Field label="Deadline time"><input type="time" value={f.deadline_time.slice(0, 5)} onChange={(e) => set('deadline_time', e.target.value)} /></Field></div>
      <div className="row"><Field label="Shortage policy" hint="Warn lets people submit with a reason; block prevents submission."><select value={f.shortage_policy} onChange={(e) => set('shortage_policy', e.target.value)}><option value="warn">Warn (reason required)</option><option value="block">Block</option></select></Field>
        <Field label="Overtime policy"><select value={f.overtime_policy} onChange={(e) => set('overtime_policy', e.target.value)}><option value="warn">Warn (reason required)</option><option value="block">Block</option></select></Field></div>
      <div className="row"><Field label="Grace working days after leave/holiday"><input type="number" min={0} max={10} value={f.grace_working_days} onChange={(e) => set('grace_working_days', e.target.value)} /></Field>
        <Field label="Correction window (working days)" hint="After a sheet is returned."><input type="number" min={0} max={10} value={f.correction_working_days} onChange={(e) => set('correction_working_days', e.target.value)} /></Field></div>
      <Field label="Daily limit (minutes)" hint="Per-day maximum before warning/blocking. Hard ceiling is 24h."><input type="number" min={60} max={1440} value={f.daily_limit_minutes} onChange={(e) => set('daily_limit_minutes', e.target.value)} /></Field>
    </Card>);
}

function Units() {
  const q = useOrgUnits();
  const [open, setOpen] = useState(false); const [f, setF] = useState({name: '', parent_id: ''});
  const add = useAction(() => post('/org-units/', {name: f.name, ...(f.parent_id ? {parent_id: f.parent_id} : {})}), {ok: 'Department created.', invalidate: [['org-units']], onDone: () => { setOpen(false); setF({name: '', parent_id: ''}); }});
  const arch = useAction((u: OrgUnit) => post(`/org-units/${u.id}/archive/`), {ok: 'Department archived.', invalidate: [['org-units']]});
  const units = (q.data ?? []).filter((u) => !u.archived);
  const tree = (pid: string | null): React.ReactNode => {
    const kids = units.filter((u) => u.parent_id === pid);
    return kids.length === 0 ? null : <ul className={pid ? 'tree' : 'notes'}>{kids.map((u) => <li key={u.id} style={pid ? undefined : {display: 'block'}}><div className="cell-who" style={{justifyContent: 'space-between'}}><strong>{u.name}</strong>
      <Btn className="sm ghost" onClick={() => arch.mutate(u)}>Archive</Btn></div>{tree(u.id)}</li>)}</ul>;
  };
  return (<>
    <div className="toolbar"><span className="grow" /><Btn variant="primary" icon="plus" onClick={() => setOpen(true)}>Add department</Btn></div>
    <Card pad={false}>{q.isLoading ? <Skeleton /> : units.length === 0 ? <Empty icon="building" title="No departments" /> : tree(null)}</Card>
    <Drawer open={open} onClose={() => setOpen(false)} title="Add department" footer={<><Btn onClick={() => setOpen(false)}>Cancel</Btn><Btn variant="primary" disabled={add.isPending || f.name.trim().length < 2} onClick={() => add.mutate()}>Create</Btn></>}>
      <Field label="Name"><input value={f.name} onChange={(e) => setF({...f, name: e.target.value})} /></Field>
      <Field label="Parent (optional)"><select value={f.parent_id} onChange={(e) => setF({...f, parent_id: e.target.value})}><option value="">Top level</option>{units.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select></Field></Drawer></>);
}

function Periods() {
  const q = useQuery({queryKey: ['periods'], queryFn: () => get<{week_start: string; reason: string}[]>('/periods/')});
  const [week, setWeek] = useState(addDays(mondayOf(), -7)); const [reason, setReason] = useState('');
  const lock = useAction(() => post<{sheets_locked: number}>(`/periods/${week}/lock/`, {reason}), {ok: (r) => `Period closed; ${r.sheets_locked} approved sheet(s) locked.`, invalidate: [['periods']], onDone: () => setReason('')});
  const unlock = useAction((w: string) => post(`/periods/${w}/unlock/`, {reason: 'Reopened from admin screen'}), {ok: 'Period reopened.', invalidate: [['periods']]});
  return (<>
    <Banner kind="info">Closing a period locks approved timesheets for that week. Reopening requires a reason and preserves the approved version.</Banner>
    <Card title="Close a week"><div className="row"><Field label="Week starting (Monday)"><input type="date" value={week} onChange={(e) => setWeek(e.target.value)} /></Field>
      <Field label="Reason (optional)"><input value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} /></Field></div>
      <Btn variant="primary" icon="lock" disabled={lock.isPending} onClick={() => lock.mutate()}>Close period</Btn></Card>
    <Card pad={false} title="Closed periods">{q.isLoading ? <Skeleton rows={2} /> : (q.data ?? []).length === 0 ? <Empty icon="lock" title="No closed periods" /> :
      <div className="tablewrap"><table><thead><tr><th scope="col">Week of</th><th scope="col">Reason</th><th scope="col" /></tr></thead>
        <tbody>{q.data!.map((p) => <tr key={p.week_start}><th scope="row">{fmtDate(p.week_start)} <Tone kind="mute">closed</Tone></th><td className="muted">{p.reason}</td>
          <td className="num"><Btn className="sm" onClick={() => unlock.mutate(p.week_start)}>Reopen</Btn></td></tr>)}</tbody></table></div>}</Card></>);
}
