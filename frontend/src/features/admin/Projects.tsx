import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {api, get, post} from '../../api/client';
import {useEmployees, useProjects} from '../../api/hooks';
import type {ProjectFull, Task} from '../../api/types';
import {useAuth} from '../../auth';
import {Btn, Card, Drawer, Empty, Field, Icon, PageHeader, Skeleton, Tone, useAction} from '../../components/kit';
import {fmtHM} from '../../util';

const blank = {code: '', name: '', client: '', owner_id: '', start_date: '', end_date: '', billable: true, budget_hours: ''};

export function ProjectsPage() {
  const {has, me} = useAuth();
  const admin = has('admin'); const creator = admin || has('manager') || has('project_manager');
  const q = useProjects(); const emps = useEmployees();
  const [show, setShow] = useState('active');
  const [create, setCreate] = useState(false); const [f, setF] = useState(blank);
  const [edit, setEdit] = useState<ProjectFull | null>(null); const [ef, setEf] = useState(blank);
  const [tasksFor, setTasksFor] = useState<ProjectFull | null>(null);
  const rows = (q.data ?? []).filter((p) => show === 'all' || p.status === show);
  const owner = (id: string) => emps.data?.find((e) => e.id === id)?.name ?? '—';
  const body = (x: typeof blank) => ({name: x.name, client: x.client, start_date: x.start_date || null, end_date: x.end_date || null, billable: x.billable,
    budget_minutes: x.budget_hours ? Math.round(parseFloat(x.budget_hours) * 60) : null});
  const add = useAction(() => post('/projects/', {code: f.code, ...(admin ? {owner_id: f.owner_id} : {}), ...body(f)}), {ok: 'Project created.', invalidate: [['projects-full'], ['projects']], onDone: () => { setCreate(false); setF(blank); }});
  const save = useAction(() => api('PATCH', `/projects/${edit!.id}/`, {...body(ef), ...(admin && ef.owner_id ? {owner_id: ef.owner_id} : {})}), {ok: 'Project updated.', invalidate: [['projects-full'], ['projects']], onDone: () => setEdit(null)});
  const archive = useAction((p: ProjectFull) => api('PATCH', `/projects/${p.id}/`, {status: p.status === 'active' ? 'archived' : 'active'}), {ok: 'Project status updated.', invalidate: [['projects-full'], ['projects']]});
  const canEdit = (p: ProjectFull) => admin || p.owner_id === me?.employee_id;

  return (
    <><PageHeader title="Projects & tasks" subtitle="Archive finished projects; historical time is never deleted."
      actions={creator && <Btn variant="primary" icon="plus" onClick={() => setCreate(true)}>New project</Btn>} />
      <div className="toolbar"><select aria-label="Show" style={{width: 170}} value={show} onChange={(e) => setShow(e.target.value)}><option value="active">Active</option><option value="archived">Archived</option><option value="all">All</option></select></div>
      <Card pad={false}>{q.isLoading ? <Skeleton /> : rows.length === 0 ? <Empty icon="folder" title="No projects" /> :
        <div className="tablewrap"><table><thead><tr><th scope="col">Project</th><th scope="col">Owner</th><th scope="col">Billing</th><th scope="col">Budget</th><th scope="col">Status</th><th scope="col"><span className="sr">Actions</span></th></tr></thead>
          <tbody>{rows.map((p) => <tr key={p.id}><th scope="row">{p.name}<small className="muted" style={{display: 'block'}}>{p.code}{p.client ? ` · ${p.client}` : ''}</small></th><td>{owner(p.owner_id)}</td>
            <td>{p.billable ? <Tone kind="info">Billable</Tone> : <Tone kind="mute">Non-billable</Tone>}</td><td>{p.budget_minutes ? fmtHM(p.budget_minutes) : '—'}</td>
            <td><Tone kind={p.status === 'active' ? 'ok' : 'mute'}>{p.status}</Tone></td>
            <td className="num"><span className="head-actions" style={{justifyContent: 'flex-end', flexWrap: 'nowrap'}}>
              <Btn className="sm" onClick={() => setTasksFor(p)}>Tasks</Btn>
              {canEdit(p) && <><Btn className="sm ghost" aria-label={`Edit ${p.name}`} onClick={() => { setEf({code: p.code, name: p.name, client: p.client, owner_id: p.owner_id, start_date: p.start_date ?? '', end_date: p.end_date ?? '', billable: p.billable, budget_hours: p.budget_minutes ? String(p.budget_minutes / 60) : ''}); setEdit(p); }}><Icon name="pencil" size={15} /></Btn>
                <Btn className="sm ghost" onClick={() => archive.mutate(p)}>{p.status === 'active' ? 'Archive' : 'Restore'}</Btn></>}</span></td></tr>)}</tbody></table></div>}</Card>

      <Drawer open={create} onClose={() => setCreate(false)} title="New project" footer={<><Btn onClick={() => setCreate(false)}>Cancel</Btn><Btn variant="primary" disabled={add.isPending || !f.code || !f.name || (admin && !f.owner_id)} onClick={() => add.mutate()}>Create</Btn></>}>
        <Form f={f} setF={setF} emps={emps.data ?? []} codeEditable admin={admin} /></Drawer>
      <Drawer open={!!edit} onClose={() => setEdit(null)} title={`Edit ${edit?.code ?? ''}`} footer={<><Btn onClick={() => setEdit(null)}>Cancel</Btn><Btn variant="primary" disabled={save.isPending || !ef.name} onClick={() => save.mutate()}>Save</Btn></>}>
        <Form f={ef} setF={setEf} emps={emps.data ?? []} codeEditable={false} admin={admin} /></Drawer>
      {tasksFor && <Tasks project={tasksFor} canAdd={canEdit(tasksFor)} onClose={() => setTasksFor(null)} />}</>);
}

function Form({f, setF, emps, codeEditable, admin}: {f: typeof blank; setF: (x: typeof blank) => void; emps: {id: string; name: string; status: string}[]; codeEditable: boolean; admin: boolean}) {
  return <>
    <div className="row"><Field label="Project code" hint={codeEditable ? 'Unique, cannot be changed later.' : 'Code cannot be changed.'}><input value={f.code} disabled={!codeEditable} onChange={(e) => setF({...f, code: e.target.value})} /></Field>
      <Field label="Client"><input value={f.client} onChange={(e) => setF({...f, client: e.target.value})} /></Field></div>
    <Field label="Project name"><input value={f.name} onChange={(e) => setF({...f, name: e.target.value})} /></Field>
    {admin && <Field label="Owner"><select value={f.owner_id} onChange={(e) => setF({...f, owner_id: e.target.value})}><option value="">Select…</option>{emps.filter((e) => e.status === 'active').map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}</select></Field>}
    <div className="row"><Field label="Start date"><input type="date" value={f.start_date} onChange={(e) => setF({...f, start_date: e.target.value})} /></Field>
      <Field label="End date"><input type="date" value={f.end_date} min={f.start_date} onChange={(e) => setF({...f, end_date: e.target.value})} /></Field></div>
    <div className="row"><Field label="Budget (hours)"><input type="number" min={0} step="1" value={f.budget_hours} onChange={(e) => setF({...f, budget_hours: e.target.value})} /></Field>
      <label className="field"><span>Billable</span><span><input type="checkbox" checked={f.billable} onChange={(e) => setF({...f, billable: e.target.checked})} /> Counts toward billable utilisation</span></label></div></>;
}

function Tasks({project, canAdd, onClose}: {project: ProjectFull; canAdd: boolean; onClose: () => void}) {
  const q = useQuery({queryKey: ['proj-tasks', project.id], queryFn: () => get<Task[]>(`/projects/${project.id}/tasks/`)});
  const [name, setName] = useState('');
  const add = useAction(() => post(`/projects/${project.id}/tasks/`, {name}), {ok: 'Task added.', invalidate: [['proj-tasks', project.id], ['tasks']], onDone: () => setName('')});
  return (
    <Drawer open onClose={onClose} title={`${project.code} · tasks`}>
      {canAdd && <form onSubmit={(e) => { e.preventDefault(); if (name.trim().length > 1) add.mutate(); }} className="toolbar"><div className="grow"><input aria-label="New task name" placeholder="New planned task…" value={name} onChange={(e) => setName(e.target.value)} /></div>
        <Btn variant="primary" icon="plus" disabled={add.isPending || name.trim().length < 2}>Add</Btn></form>}
      {q.isLoading ? <Skeleton /> : (q.data ?? []).length === 0 ? <Empty icon="folder" title="No tasks yet" /> :
        <ul className="notes" style={{border: '1px solid var(--line)', borderRadius: 10}}>{q.data!.map((t) => <li key={t.id}><div style={{flex: 1}}>{t.name}</div>{t.adhoc && <Tone kind="warn">ad hoc</Tone>}</li>)}</ul>}
    </Drawer>);
}
