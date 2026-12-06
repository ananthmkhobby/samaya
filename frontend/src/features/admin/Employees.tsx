import {useMemo, useState} from 'react';
import {get, ApiError, post, api} from '../../api/client';
import {useEmployees, useOrgUnits} from '../../api/hooks';
import type {Employee} from '../../api/types';
import {useAuth} from '../../auth';
import {Avatar, Banner, Btn, Card, Confirm, Drawer, Empty, Field, Icon, PageHeader, Skeleton, Tone, useAction, useToast} from '../../components/kit';
import {fmtDate, iso} from '../../util';

const TYPES = ['full_time', 'part_time', 'contractor', 'intern'];
const blank = {number: '', email: '', name: '', joining_date: iso(new Date()), employment_type: 'full_time', designation: '', org_unit_id: '', manager_id: '', weekly_hours: '40'};
void get;

export function EmployeesPage() {
  const {has, me} = useAuth();
  const admin = has('admin'), mgr = has('manager') || admin;
  const q = useEmployees(); const units = useOrgUnits();
  const toast = useToast();
  const [search, setSearch] = useState(''); const [status, setStatus] = useState('active');
  const [add, setAdd] = useState(false); const [edit, setEdit] = useState<Employee | null>(null);
  const [xfer, setXfer] = useState<Employee | null>(null); const [off, setOff] = useState<Employee | null>(null);
  const [f, setF] = useState(blank); const [linkFor, setLinkFor] = useState<{name: string; email: string; link: string} | null>(null);
  const rows = useMemo(() => (q.data ?? []).filter((e) => (status === 'all' || e.status === status) &&
    `${e.name} ${e.number} ${e.email}`.toLowerCase().includes(search.toLowerCase())), [q.data, search, status]);
  const byId = useMemo(() => new Map((q.data ?? []).map((e) => [e.id, e])), [q.data]);

  const create = useAction(() => post<Employee>('/employees/', {number: f.number, email: f.email, name: f.name, joining_date: f.joining_date,
    employment_type: f.employment_type, designation: f.designation, weekly_minutes: Math.round(parseFloat(f.weekly_hours) * 60),
    ...(f.org_unit_id ? {org_unit_id: f.org_unit_id} : {}), ...(admin && f.manager_id ? {manager_id: f.manager_id} : {})}),
    {ok: 'Employee created. Send an invite so they can set a password.', invalidate: [['employees']], onDone: () => { setAdd(false); setF(blank); }});
  const invite = useAction(async (e: Employee) => ({e, r: await post<{sent: boolean; email: string; link?: string}>(`/employees/${e.id}/invite/`)}),
    {ok: ({r}) => r.sent ? `Password link emailed to ${r.email}.` : 'Email could not be sent; copy the link to share it securely.',
     onDone: (x) => { if (x && !x.r.sent && x.r.link) setLinkFor({name: x.e.name, email: x.r.email, link: x.r.link}); }});
  const reactivate = useAction((e: Employee) => post(`/employees/${e.id}/reactivate/`), {ok: 'Employee reactivated. Send a password link so they can sign in.', invalidate: [['employees']]});
  const deactivate = useAction((e: Employee) => post(`/employees/${e.id}/deactivate/`), {ok: 'Employee deactivated.', invalidate: [['employees']], onDone: () => setOff(null)});
  const [eform, setE] = useState({name: '', weekly_hours: '', contract_end_date: ''});
  const save = useAction(() => api('PATCH', `/employees/${edit!.id}/`, {name: eform.name, weekly_minutes: Math.round(parseFloat(eform.weekly_hours) * 60),
    contract_end_date: eform.contract_end_date || null}), {ok: 'Saved.', invalidate: [['employees']], onDone: () => setEdit(null)});
  const [mgrId, setMgrId] = useState(''); const [eff, setEff] = useState(iso(new Date()));
  const transfer = useAction(() => post(`/employees/${xfer!.id}/transfer/`, {manager_id: mgrId, effective: eff}), {ok: 'Reporting line updated; history is preserved.', invalidate: [['employees']], onDone: () => setXfer(null)});
  void ApiError; void toast;
  const managers = (q.data ?? []).filter((e) => e.status === 'active');

  return (
    <><PageHeader title="People" subtitle={admin ? 'Everyone in the organisation.' : 'You and your direct reports.'}
      actions={mgr && <Btn variant="primary" icon="plus" onClick={() => setAdd(true)}>Add employee</Btn>} />
      <div className="toolbar"><div className="search grow"><Icon name="search" /><input aria-label="Search people" placeholder="Search name, number or email" value={search} onChange={(e) => setSearch(e.target.value)} /></div>
        <select aria-label="Status" style={{width: 160}} value={status} onChange={(e) => setStatus(e.target.value)}><option value="active">Active</option><option value="inactive">Inactive</option><option value="all">All</option></select></div>
      <Card pad={false}>{q.isLoading ? <Skeleton rows={6} /> : rows.length === 0 ? <Empty icon="users" title="No people match" /> :
        <div className="tablewrap"><table><thead><tr><th scope="col">Name</th><th scope="col">Department</th><th scope="col">Manager</th><th scope="col">Type</th><th scope="col">Weekly</th><th scope="col">Status</th><th scope="col"><span className="sr">Actions</span></th></tr></thead>
          <tbody>{rows.map((e) => (
            <tr key={e.id}><th scope="row"><span className="cell-who"><Avatar name={e.name} /><span>{e.name}<small>{e.number} · {e.email}</small></span></span></th>
              <td>{e.org_unit?.name ?? '—'}<small className="muted" style={{display: 'block'}}>{e.designation}</small></td><td>{e.manager_id ? byId.get(e.manager_id)?.name ?? '—' : '—'}</td>
              <td>{e.employment_type.replace('_', ' ')}</td><td>{e.weekly_minutes / 60}h</td>
              <td><Tone kind={e.status === 'active' ? 'ok' : 'mute'}>{e.status}</Tone>{e.contract_end_date && <small className="muted" style={{display: 'block'}}>ends {fmtDate(e.contract_end_date)}</small>}</td>
              <td className="num"><span className="head-actions" style={{justifyContent: 'flex-end', flexWrap: 'nowrap'}}>
                {admin && e.status === 'inactive' && <Btn className="sm" onClick={() => reactivate.mutate(e)}>Reactivate</Btn>}
                {mgr && e.status === 'active' && e.id !== me?.employee_id && <>
                  <Btn className="sm ghost" aria-label={`Edit ${e.name}`} onClick={() => { setE({name: e.name, weekly_hours: String(e.weekly_minutes / 60), contract_end_date: e.contract_end_date ?? ''}); setEdit(e); }}><Icon name="pencil" size={15} /></Btn>
                  <Btn className="sm ghost" aria-label={`Send password setup or reset link to ${e.name}`} title="Send password setup / reset link" onClick={() => invite.mutate(e)}><Icon name="mail" size={15} /></Btn>
                  {admin && <Btn className="sm ghost" aria-label={`Change manager of ${e.name}`} onClick={() => { setMgrId(e.manager_id ?? ''); setXfer(e); }}><Icon name="swap" size={15} /></Btn>}
                  <Btn className="sm ghost" aria-label={`Deactivate ${e.name}`} onClick={() => setOff(e)}><Icon name="ban" size={15} /></Btn></>}</span></td></tr>))}</tbody></table></div>}</Card>

      <Drawer open={add} onClose={() => setAdd(false)} title="Add employee" footer={<><Btn onClick={() => setAdd(false)}>Cancel</Btn>
        <Btn variant="primary" disabled={create.isPending || !f.number || !f.email || !f.name || !f.designation} onClick={() => create.mutate()}>Create employee</Btn></>}>
        {!admin && <Banner kind="info">New people are added as your direct reports.</Banner>}
        <div className="row"><Field label="Employee number"><input value={f.number} onChange={(e) => setF({...f, number: e.target.value})} /></Field>
          <Field label="Joining date"><input type="date" value={f.joining_date} onChange={(e) => setF({...f, joining_date: e.target.value})} /></Field></div>
        <Field label="Full name"><input value={f.name} onChange={(e) => setF({...f, name: e.target.value})} /></Field>
        <Field label="Work email"><input type="email" value={f.email} onChange={(e) => setF({...f, email: e.target.value})} /></Field>
        <div className="row"><Field label="Designation"><input value={f.designation} onChange={(e) => setF({...f, designation: e.target.value})} /></Field>
          <Field label="Employment type"><select value={f.employment_type} onChange={(e) => setF({...f, employment_type: e.target.value})}>{TYPES.map((t) => <option key={t} value={t}>{t.replace('_', ' ')}</option>)}</select></Field></div>
        <div className="row"><Field label="Weekly hours"><input type="number" min={0} max={168} step="0.5" value={f.weekly_hours} onChange={(e) => setF({...f, weekly_hours: e.target.value})} /></Field>
          <Field label="Department" hint={admin ? undefined : 'Defaults to your own department.'}><select value={f.org_unit_id} onChange={(e) => setF({...f, org_unit_id: e.target.value})}>
            <option value="">{admin ? 'Select…' : 'My department'}</option>{units.data?.filter((u) => !u.archived).map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select></Field></div>
        {admin && <Field label="Reporting manager"><select value={f.manager_id} onChange={(e) => setF({...f, manager_id: e.target.value})}><option value="">Me</option>
          {managers.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></Field>}
      </Drawer>

      <Drawer open={!!edit} onClose={() => setEdit(null)} title={`Edit ${edit?.name ?? ''}`} footer={<><Btn onClick={() => setEdit(null)}>Cancel</Btn><Btn variant="primary" disabled={save.isPending} onClick={() => save.mutate()}>Save</Btn></>}>
        <Field label="Full name"><input value={eform.name} onChange={(e) => setE({...eform, name: e.target.value})} /></Field>
        <Field label="Weekly hours"><input type="number" min={0} max={168} step="0.5" value={eform.weekly_hours} onChange={(e) => setE({...eform, weekly_hours: e.target.value})} /></Field>
        <Field label="Contract end date" hint="Contractor access expires on this date."><input type="date" value={eform.contract_end_date} onChange={(e) => setE({...eform, contract_end_date: e.target.value})} /></Field>
      </Drawer>

      <Drawer open={!!xfer} onClose={() => setXfer(null)} title={`Change manager for ${xfer?.name ?? ''}`} footer={<><Btn onClick={() => setXfer(null)}>Cancel</Btn><Btn variant="primary" disabled={!mgrId || transfer.isPending} onClick={() => transfer.mutate()}>Apply</Btn></>}>
        <Banner kind="info">The previous reporting line is kept for historical reports.</Banner>
        <Field label="New manager"><select value={mgrId} onChange={(e) => setMgrId(e.target.value)}><option value="">Select…</option>{managers.filter((m) => m.id !== xfer?.id).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></Field>
        <Field label="Effective from"><input type="date" value={eff} onChange={(e) => setEff(e.target.value)} /></Field>
      </Drawer>

      <Drawer open={!!linkFor} onClose={() => setLinkFor(null)} title="Share this password link" footer={<Btn onClick={() => setLinkFor(null)}>Done</Btn>}>
        <p>Email is not configured, so <strong>{linkFor?.name}</strong> ({linkFor?.email}) has not been emailed. Send them this single-use link (valid 3 days) through a secure channel. Anyone who opens it can set that person's password.</p>
        <Field label="Link"><input readOnly value={linkFor?.link ?? ''} onFocus={(e) => e.currentTarget.select()} /></Field>
        <Btn onClick={() => { navigator.clipboard?.writeText(linkFor?.link ?? ''); toast('ok', 'Link copied.'); }}>Copy link</Btn></Drawer>
      <Confirm open={!!off} danger title="Deactivate employee?" confirmLabel="Deactivate" busy={deactivate.isPending} onClose={() => setOff(null)} onConfirm={() => deactivate.mutate(off!)}>
        <p><strong>{off?.name}</strong> will lose access. Their history and approved timesheets are kept — nothing is deleted.</p></Confirm></>);
}
