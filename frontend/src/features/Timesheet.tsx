import {useEffect, useMemo, useRef, useState} from 'react';
import {useLocation} from 'react-router-dom';
import {useMutation, useQuery, useQueryClient} from '@tanstack/react-query';
import {ApiError, get, post, put} from '../api/client';
import type {Entry, Page, Project, Sheet, Task} from '../api/types';
import {StatusBadge} from '../components/ui';
import {Banner, Btn, Card, Drawer, Field, Icon, PageHeader, Skeleton, Stat} from '../components/kit';
import {addDays, dayLabel, fmtDate, fmtHM, mondayOf, parseDuration} from '../util';

type Row = {key: string; kind: 'task' | 'activity'; id: string; label: string};
type Cells = Record<string, string>;              // `${rowKey}|${date}` -> raw text
const ck = (row: string, date: string) => `${row}|${date}`;

export function TimesheetPage() {
  const qc = useQueryClient();
  const loc = useLocation();
  const [week, setWeek] = useState<string>((loc.state as {week?: string} | null)?.week ?? mondayOf());
  const sheetQ = useQuery({queryKey: ['sheet', week], queryFn: () => post<Sheet>('/timesheets/', {week_start: week})});
  const sheet = sheetQ.data;

  const projects = useQuery({queryKey: ['projects'], queryFn: () => get<Page<Project>>('/projects/')});
  const tasksQ = useQuery({
    queryKey: ['tasks', projects.data?.results.map((p) => p.id).join(',')], enabled: !!projects.data,
    queryFn: async () => (await Promise.all(projects.data!.results.map(async (p) =>
      (await get<Task[]>(`/projects/${p.id}/tasks/`)).map((t) => ({...t, project_code: p.code}))))).flat(),
  });

  const acts = useQuery({queryKey: ['activities'], queryFn: () => get<{id: string; code: string; name: string; time_off: boolean}[]>('/activities/')});
  const [extraRows, setExtra] = useState<Row[]>([]);
  const [cells, setCells] = useState<Cells>({});
  const [dirty, setDirty] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle');
  const [msg, setMsg] = useState<{kind: 'error' | 'ok' | 'warn'; text: string} | null>(null);
  const [reason, setReason] = useState('');
  const [needReason, setNeedReason] = useState(false);
  const revRef = useRef(0);

  // hydrate local grid from the server copy whenever it changes and there are no unsaved edits
  useEffect(() => {
    if (!sheet) return;
    revRef.current = sheet.revision;
    if (!dirty) {
      const c: Cells = {};
      for (const e of sheet.entries) c[ck(rowKeyOf(e), e.work_date)] = fmtHM(e.minutes);
      setCells(c);
      setConflict(false);
    }
  }, [sheet?.id, sheet?.revision]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { setDirty(false); setExtra([]); setMsg(null); setNeedReason(false); setSaveState('idle'); }, [week]);

  const rows: Row[] = useMemo(() => {
    const map = new Map<string, Row>();
    for (const e of sheet?.entries ?? []) {
      const key = rowKeyOf(e);
      map.set(key, e.task ? {key, kind: 'task', id: e.task.id, label: `${e.task.project_code} · ${e.task.name}`}
                          : {key, kind: 'activity', id: e.activity!.id, label: `Activity · ${acts.data?.find((a) => a.id === e.activity!.id)?.name ?? e.activity!.code}`});
    }
    for (const t of tasksQ.data ?? []) {
      if (!map.has('t:' + t.id)) map.set('t:' + t.id, {key: 't:' + t.id, kind: 'task', id: t.id, label: `${(t as any).project_code} · ${t.name}`});
    }
    for (const r of extraRows) map.set(r.key, r);
    return [...map.values()].sort((a, b) => a.label.localeCompare(b.label));
  }, [sheet, tasksQ.data, extraRows, acts.data]);

  const days = sheet?.days ?? [];
  const parsed = useMemo(() => {
    const m: Record<string, number | null> = {};
    for (const [k, v] of Object.entries(cells)) m[k] = parseDuration(v);
    return m;
  }, [cells]);
  const invalid = Object.values(parsed).some((v) => v === null);
  const dayTotal = (d: string) => rows.reduce((s, r) => s + (parsed[ck(r.key, d)] ?? 0), 0);
  const rowTotal = (r: Row) => days.reduce((s, d) => s + (parsed[ck(r.key, d.date)] ?? 0), 0);
  const booked = days.reduce((s, d) => s + dayTotal(d.date), 0);
  const sum = sheet?.summary;
  const expected = sum?.expected_minutes ?? 0;
  const shortage = Math.max(0, expected - booked);
  const overtime = Math.max(0, booked - (sum?.capacity_minutes ?? expected));
  const editable = !!sheet?.editable;

  const buildPayload = () => {
    const out: {work_date: string; task_id?: string; activity_id?: string; minutes: number}[] = [];
    for (const r of rows) for (const d of days) {
      const m = parsed[ck(r.key, d.date)];
      if (m && m > 0) out.push({work_date: d.date, minutes: m, ...(r.kind === 'task' ? {task_id: r.id} : {activity_id: r.id})});
    }
    return out;
  };

  const save = useMutation({
    mutationFn: () => put<Sheet>(`/timesheets/${sheet!.id}/entries/`, {expected_revision: revRef.current, entries: buildPayload()}),
    onMutate: () => setSaveState('saving'),
    onSuccess: (s) => { qc.setQueryData(['sheet', week], s); revRef.current = s.revision; setDirty(false); setSaveState('saved'); setMsg(null); },
    onError: (e) => {
      setSaveState('error');
      if (e instanceof ApiError && e.code === 'stale_revision') setConflict(true);
      else setMsg({kind: 'error', text: e instanceof ApiError ? `${e.message} ${JSON.stringify((e.fieldErrors as any).entries ?? '')}` : 'Save failed'});
    },
  });

  // debounced autosave (only when nothing is invalid and no conflict)
  useEffect(() => {
    if (!dirty || invalid || conflict || !editable) return;
    const h = setTimeout(() => save.mutate(), 1200);
    return () => clearTimeout(h);
  }, [cells, dirty, invalid, conflict, editable]);   // eslint-disable-line react-hooks/exhaustive-deps

  const reload = () => { setDirty(false); setConflict(false); qc.invalidateQueries({queryKey: ['sheet', week]}); };

  // Copy last week: fills only EMPTY cells, skips time-off rows (leave comes from leave records), then autosave takes over.
  const copyPrev = useMutation({
    mutationFn: async () => {
      const prev = addDays(week, -7);
      const list = await get<{id: string; week_start: string}[]>('/timesheets/');
      const hit = list.find((r) => r.week_start === prev);
      if (!hit) throw new Error('There is no timesheet for last week to copy.');
      return get<Sheet>(`/timesheets/${hit.id}/`);
    },
    onSuccess: (p) => {
      const timeOff = new Set((acts.data ?? []).filter((a) => a.time_off).map((a) => a.id));
      const next: Cells = {...cells}; const add: Row[] = []; let n = 0;
      for (const e of p.entries) {
        if (e.activity && timeOff.has(e.activity.id)) continue;
        const key = rowKeyOf(e); const k = ck(key, addDays(e.work_date, 7));
        if (!days.some((d) => d.date === addDays(e.work_date, 7)) || (next[k] ?? '').trim() !== '') continue;
        next[k] = fmtHM(e.minutes); n++;
        add.push(e.task ? {key, kind: 'task', id: e.task.id, label: `${e.task.project_code} · ${e.task.name}`}
                        : {key, kind: 'activity', id: e.activity!.id, label: `Activity · ${acts.data?.find((a) => a.id === e.activity!.id)?.name ?? e.activity!.code}`});
      }
      if (!n) { setMsg({kind: 'warn', text: 'Nothing to copy: last week has no hours, or this week already has them.'}); return; }
      setExtra((x) => [...x, ...add.filter((r) => !x.some((y) => y.key === r.key))]);
      setCells(next); setDirty(true); setMsg({kind: 'ok', text: `Copied ${n} entries from last week. Review them; they save automatically.`});
    },
    onError: (e) => setMsg({kind: 'warn', text: (e as Error).message}),
  });

  const transition = useMutation({
    mutationFn: (action: 'submit' | 'recall') => post<Sheet>(`/timesheets/${sheet!.id}/${action}/`, {expected_revision: revRef.current, reason}),
    onSuccess: (s, action) => { qc.setQueryData(['sheet', week], s); setNeedReason(false); setReason('');
      qc.invalidateQueries({queryKey: ['history']});
      setMsg({kind: 'ok', text: action === 'submit' ? 'Timesheet submitted.' : 'Timesheet recalled to draft.'}); },
    onError: (e) => {
      if (e instanceof ApiError && e.fieldErrors && 'reason' in e.fieldErrors) { setNeedReason(true); setMsg({kind: 'warn', text: e.message}); }
      else if (e instanceof ApiError && e.code === 'stale_revision') setConflict(true);
      else setMsg({kind: 'error', text: e instanceof ApiError ? e.message : 'Action failed'});
    },
  });

  const [adhocOpen, setAdhocOpen] = useState(false);
  const [adhocProject, setAdhocProject] = useState('');
  const [adhocName, setAdhocName] = useState('');
  const adhoc = useMutation({
    mutationFn: () => post<Task>('/tasks/adhoc/', {project_id: adhocProject, name: adhocName}),
    onSuccess: (t) => { qc.invalidateQueries({queryKey: ['tasks']}); setExtra((x) => [...x, {key: 't:' + t.id, kind: 'task', id: t.id, label: `Ad hoc · ${t.name}`}]);
      setAdhocOpen(false); setAdhocName(''); },
    onError: (e) => setMsg({kind: 'error', text: e instanceof ApiError ? e.message : 'Could not create task'}),
  });

  const [mobileDay, setMobileDay] = useState(0);
  const edit = (r: Row, d: string, v: string) => { setCells((c) => ({...c, [ck(r.key, d)]: v})); setDirty(true); setSaveState('idle'); };

  if (sheetQ.isLoading) return <Skeleton rows={7} />;
  if (sheetQ.error || !sheet) return <Banner kind="error">{(sheetQ.error as Error)?.message ?? 'Could not load timesheet'}</Banner>;

  const flex = shortage > 0 || overtime > 0;
  const saveLabel = saveState === 'saving' ? 'Saving…' : saveState === 'saved' ? 'All changes saved' : dirty ? 'Unsaved changes' : '';
  return (
    <>
      <PageHeader title="Timesheet" subtitle={<span aria-live="polite">{saveLabel || 'Enter hours as 7.5 or 7:30. Changes save automatically.'}</span>}
        actions={<>
          <StatusBadge status={sheet.status} />
          <div className="weeknav" role="group" aria-label="Week">
            <button className="btn ghost icon-only" onClick={() => setWeek(addDays(week, -7))} aria-label="Previous week"><Icon name="left" /></button>
            <span>{fmtDate(week)} – {fmtDate(addDays(week, 6))}</span>
            <button className="btn ghost icon-only" onClick={() => setWeek(addDays(week, 7))} aria-label="Next week"><Icon name="right" /></button></div>
          <Btn onClick={() => setWeek(mondayOf())}>This week</Btn></>} />

      {conflict && <Banner kind="warn">This timesheet changed elsewhere (for example via Ask Samaya or another tab). <button className="btn sm" onClick={reload}>Reload latest</button> Unsaved edits will be discarded.</Banner>}
      {msg && <Banner kind={msg.kind}>{msg.text}</Banner>}
      {invalid && <Banner kind="warn">Some cells are not valid durations. Use 7.5 or 7:30.</Banner>}
      {!editable && <Banner kind="info">This timesheet is {sheet.status} and read-only.{sheet.status === 'submitted' ? ' Recall it to edit.' : ''}</Banner>}

      <div className="stats" role="group" aria-label="Week summary">
        <Stat label="Expected" value={fmtHM(expected)} hint="after leave and holidays" />
        <Stat label="Booked" value={fmtHM(booked)} tone={!flex ? 'good' : undefined} />
        <Stat label="Shortage" value={<>{shortage ? '▼ ' : ''}{fmtHM(shortage)}</>} tone={shortage ? 'warn' : 'good'} />
        <Stat label="Overtime" value={<>{overtime ? '▲ ' : ''}{fmtHM(overtime)}</>} tone={overtime ? 'bad' : 'good'} />
      </div>

      <div className="mobile-days" role="tablist" aria-label="Day">
        {days.map((d, i) => <button key={d.date} role="tab" aria-selected={i === mobileDay} onClick={() => setMobileDay(i)}>{dayLabel(d.date)}</button>)}
      </div>

      <Card pad={false} title="Hours" actions={editable && <span className="head-actions">
        <select aria-label="Add an activity row" style={{width: 190}} value="" onChange={(e) => { const a = acts.data?.find((x) => x.id === e.target.value); if (a) setExtra((x) => x.some((r) => r.key === 'a:' + a.id) ? x : [...x, {key: 'a:' + a.id, kind: 'activity', id: a.id, label: `Activity · ${a.name}`}]); }}>
          <option value="">+ Add activity…</option>{acts.data?.map((a) => <option key={a.id} value={a.id}>{a.name}{a.time_off ? ' (time off)' : ''}</option>)}</select>
        <Btn icon="plus" className="sm" disabled={copyPrev.isPending} onClick={() => copyPrev.mutate()}>Copy last week</Btn>
        <Btn icon="plus" className="sm" onClick={() => setAdhocOpen(true)}>Ad hoc task</Btn></span>}>
        <div className="gridwrap">
          <table className="grid">
            <caption className="sr">Hours per task and day. Enter hours as 7.5 or 7:30.</caption>
            <thead><tr><th scope="col">Task</th>
              {days.map((d, i) => <th scope="col" key={d.date} className={`${i === mobileDay ? 'show' : ''} ${d.scheduled_minutes === 0 ? 'off' : ''}`}>{dayLabel(d.date)}
                <small>{d.scheduled_minutes === 0 ? 'off' : d.credited_minutes ? `leave ${fmtHM(d.credited_minutes)}` : fmtHM(d.scheduled_minutes)}</small></th>)}
              <th scope="col">Total</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.key}>
                  <th scope="row">{r.label}</th>
                  {days.map((d, i) => { const k = ck(r.key, d.date); const bad = parsed[k] === null;
                    return <td key={d.date} className={i === mobileDay ? 'show' : ''}>
                      <input inputMode="decimal" value={cells[k] ?? ''} disabled={!editable} placeholder="–"
                        aria-label={`${r.label}, ${dayLabel(d.date)}`} aria-invalid={bad} className={bad ? 'bad' : ''}
                        onChange={(e) => edit(r, d.date, e.target.value)} />
                    </td>; })}
                  <td className="tot">{fmtHM(rowTotal(r))}</td>
                </tr>))}
              {rows.length === 0 && <tr><td colSpan={9} className="muted">No tasks available. You can book to projects you are allocated to, or add an ad hoc task.</td></tr>}
            </tbody>
            <tfoot><tr><th scope="row">Day total</th>
              {days.map((d, i) => { const t = dayTotal(d.date); return <td key={d.date} className={`tot ${i === mobileDay ? 'show' : ''} ${t > 1440 ? 'over' : ''}`}>
                {t > 1440 ? '⚠ ' : ''}{fmtHM(t)}</td>; })}
              <td className="tot">{fmtHM(booked)}</td></tr></tfoot>
          </table>
        </div>
      </Card>

      {editable && <Card title="Submit this week">
        {flex && <p className="muted small">{shortage ? `You are ${fmtHM(shortage)} short of expected hours.` : `You are ${fmtHM(overtime)} over capacity.`} A reason is required to submit.</p>}
        {(needReason || flex) && <Field label={`Reason for ${shortage ? 'shortage' : 'overtime'}`}><input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} placeholder="Required" /></Field>}
        <div className="head-actions">
          <Btn variant="primary" icon="send" disabled={transition.isPending || invalid || conflict || (dirty && saveState !== 'saved') || (flex && !reason.trim())}
            onClick={() => transition.mutate('submit')}>Submit for approval</Btn>
          {dirty && <Btn onClick={() => save.mutate()} disabled={invalid || save.isPending || conflict}>Save now</Btn>}
        </div></Card>}
      {sheet.status === 'submitted' && <Btn icon="undo" onClick={() => transition.mutate('recall')} disabled={transition.isPending}>Recall to edit</Btn>}

      <Drawer open={adhocOpen} onClose={() => setAdhocOpen(false)} title="New ad hoc task"
        footer={<><Btn onClick={() => setAdhocOpen(false)}>Cancel</Btn><Btn variant="primary" disabled={adhoc.isPending || !adhocProject || adhocName.trim().length < 2} onClick={() => adhoc.mutate()}>Create task</Btn></>}>
        <Field label="Project"><select value={adhocProject} onChange={(e) => setAdhocProject(e.target.value)}>
          <option value="">Select…</option>{projects.data?.results.map((p) => <option key={p.id} value={p.id}>{p.code} – {p.name}</option>)}</select></Field>
        <Field label="Task name"><input maxLength={200} value={adhocName} onChange={(e) => setAdhocName(e.target.value)} /></Field>
        <p className="muted small">Ad hoc tasks are visible to you and are reviewed by your manager as part of weekly approval.</p>
      </Drawer>
    </>);
}

function rowKeyOf(e: Entry) { return e.task ? 't:' + e.task.id : 'a:' + e.activity!.id; }
