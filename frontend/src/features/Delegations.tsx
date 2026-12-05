import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {get, post} from '../api/client';
import type {Delegation} from '../api/types';
import {useEmployees} from '../api/hooks';
import {Banner, Btn, Card, Drawer, Empty, Field, PageHeader, Skeleton, Tone, useAction} from '../components/kit';
import {fmtDate, iso} from '../util';

export function DelegationsPage() {
  const q = useQuery({queryKey: ['delegations'], queryFn: () => get<Delegation[]>('/delegations/')});
  const emps = useEmployees();
  const [open, setOpen] = useState(false);
  const today = iso(new Date());
  const [f, setF] = useState({delegate_id: '', start: today, end: today});
  const create = useAction(() => post('/delegations/', f), {ok: 'Delegation created.', invalidate: [['delegations']], onDone: () => setOpen(false)});
  return (
    <><PageHeader title="Delegations" subtitle="Let a colleague approve on your behalf while you are away. No one can approve their own timesheet."
      actions={<Btn variant="primary" icon="plus" onClick={() => setOpen(true)}>New delegation</Btn>} />
      <Card pad={false}>{q.isLoading ? <Skeleton /> : (q.data ?? []).length === 0 ? <Empty icon="swap" title="No delegations">Create one before you go on leave.</Empty> :
        <div className="tablewrap"><table><thead><tr><th scope="col">Manager</th><th scope="col">Delegate</th><th scope="col">From</th><th scope="col">Until</th><th scope="col" /></tr></thead>
          <tbody>{q.data!.map((d) => <tr key={d.id}><th scope="row">{d.manager}</th><td>{d.delegate}</td><td>{fmtDate(d.start)}</td>
            <td>{d.end_exclusive ? fmtDate(new Date(new Date(d.end_exclusive).getTime() - 864e5).toISOString().slice(0, 10)) : 'open'}</td><td>{d.mine && <Tone kind="info">Yours</Tone>}</td></tr>)}</tbody></table></div>}</Card>
      <Drawer open={open} onClose={() => setOpen(false)} title="New delegation" footer={<><Btn onClick={() => setOpen(false)}>Cancel</Btn><Btn variant="primary" disabled={!f.delegate_id || create.isPending} onClick={() => create.mutate()}>Create</Btn></>}>
        <Banner kind="info">The delegate gains approval rights for your direct reports only for these dates.</Banner>
        <Field label="Delegate"><select value={f.delegate_id} onChange={(e) => setF({...f, delegate_id: e.target.value})}><option value="">Select…</option>
          {emps.data?.filter((e) => e.status === 'active').map((e) => <option key={e.id} value={e.id}>{e.name} ({e.number})</option>)}</select></Field>
        <div className="row"><Field label="From"><input type="date" value={f.start} onChange={(e) => setF({...f, start: e.target.value})} /></Field>
          <Field label="Until (inclusive)"><input type="date" min={f.start} value={f.end} onChange={(e) => setF({...f, end: e.target.value})} /></Field></div>
      </Drawer></>);
}
