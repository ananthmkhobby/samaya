import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {get, post} from '../../api/client';
import {useEmployees} from '../../api/hooks';
import type {Grant} from '../../api/types';
import {Avatar, Banner, Btn, Card, Confirm, Drawer, Empty, Field, PageHeader, Skeleton, Tone, useAction} from '../../components/kit';
import {fmtDate} from '../../util';

const ROLES: Record<string, {label: string; help: string}> = {
  admin: {label: 'Administrator', help: 'Organisation, policy, all people and projects, roles, audit, period close/reopen.'},
  manager: {label: 'Manager', help: 'Manages direct reports: approvals, allocations, leave, reminders, team reports.'},
  project_manager: {label: 'Project manager', help: 'Labelled role; project rights come from owning a project (edit project, add tasks).'},
  finance: {label: 'Finance / auditor', help: 'Read-only approved data and cost reports. No self-approval.'}};

export function RolesPage() {
  const q = useQuery({queryKey: ['roles'], queryFn: () => get<Grant[]>('/admin-api/roles/')});
  const emps = useEmployees();
  const [open, setOpen] = useState(false); const [f, setF] = useState({employee_id: '', role: 'manager'}); const [rev, setRev] = useState<Grant | null>(null);
  const grant = useAction(() => post('/admin-api/roles/', f), {ok: 'Role granted.', invalidate: [['roles']], onDone: () => setOpen(false)});
  const revoke = useAction((g: Grant) => post(`/admin-api/roles/${g.id}/revoke/`), {ok: 'Role revoked — effective immediately.', invalidate: [['roles']], onDone: () => setRev(null)});
  return (
    <><PageHeader title="Roles & access" subtitle="Everyone is an employee. These grants add organisation-wide authority." actions={<Btn variant="primary" icon="plus" onClick={() => setOpen(true)}>Grant role</Btn>} />
      <Banner kind="info">Role changes apply on the person's next request. Every grant and revoke is written to the audit log. The last administrator cannot be removed.</Banner>
      <Card pad={false}>{q.isLoading ? <Skeleton /> : (q.data ?? []).length === 0 ? <Empty icon="key" title="No role grants" /> :
        <div className="tablewrap"><table><thead><tr><th scope="col">Person</th><th scope="col">Role</th><th scope="col">Since</th><th scope="col" /></tr></thead>
          <tbody>{q.data!.map((g) => <tr key={g.id}><th scope="row"><span className="cell-who"><Avatar name={g.name || g.email} /><span>{g.name}<small>{g.email}</small></span></span></th>
            <td><Tone kind={g.role === 'admin' ? 'bad' : g.role === 'finance' ? 'info' : 'ok'}>{ROLES[g.role]?.label ?? g.role}</Tone></td><td>{fmtDate(g.from)}</td>
            <td className="num"><Btn className="sm ghost" onClick={() => setRev(g)}>Revoke</Btn></td></tr>)}</tbody></table></div>}</Card>
      <Drawer open={open} onClose={() => setOpen(false)} title="Grant role" footer={<><Btn onClick={() => setOpen(false)}>Cancel</Btn><Btn variant="primary" disabled={grant.isPending || !f.employee_id} onClick={() => grant.mutate()}>Grant</Btn></>}>
        <Field label="Person"><select value={f.employee_id} onChange={(e) => setF({...f, employee_id: e.target.value})}><option value="">Select…</option>{emps.data?.filter((e) => e.status === 'active').map((e) => <option key={e.id} value={e.id}>{e.name} ({e.number})</option>)}</select></Field>
        <Field label="Role" hint={ROLES[f.role]?.help}><select value={f.role} onChange={(e) => setF({...f, role: e.target.value})}>{Object.entries(ROLES).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</select></Field></Drawer>
      <Confirm open={!!rev} danger title="Revoke role?" confirmLabel="Revoke" busy={revoke.isPending} onClose={() => setRev(null)} onConfirm={() => revoke.mutate(rev!)}>
        <p><strong>{rev?.name}</strong> will immediately lose the {ROLES[rev?.role ?? '']?.label} role.</p></Confirm></>);
}
