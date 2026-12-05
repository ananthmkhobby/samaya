import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {get, post} from '../api/client';
import {Avatar, Banner, Btn, Card, Empty, Icon, PageHeader, Skeleton, Stat, Tone, useAction} from '../components/kit';
import {addDays, fmtDate, mondayOf} from '../util';

type Rep = {week_start: string; eligible: number; completed: number; compliance: number | null; counts: Record<string, number>; no_data: boolean;
  rows: {employee: string; name: string; state: string; late?: boolean; deadline?: string; employee_id?: string}[]};
const KIND: Record<string, 'ok' | 'warn' | 'bad' | 'info' | 'mute'> = {approved: 'ok', awaiting_approval: 'info', overdue: 'bad', draft: 'warn', not_started: 'mute', extended: 'warn', exempt: 'mute'};
const ICON: Record<string, string> = {approved: '✓', awaiting_approval: '⏳', overdue: '❗', draft: '✎', not_started: '○', extended: '⏱', exempt: '–'};

export function TeamPage() {
  const [week, setWeek] = useState(addDays(mondayOf(), -7));
  const q = useQuery({queryKey: ['compliance', week], queryFn: () => get<Rep>(`/reports/compliance/?week_start=${week}`)});
  const d = q.data;
  const [sel, setSel] = useState<Record<string, boolean>>({});
  const ids = Object.keys(sel).filter((k) => sel[k]);
  const remind = useAction(() => post('/reminders/', {employee_ids: ids, week_start: week}), {ok: 'Reminders sent.', onDone: () => setSel({})});
  return (
    <><PageHeader title="Team compliance" subtitle="Submission status for the people you manage."
      actions={<>{ids.length > 0 && <Btn icon="mail" disabled={remind.isPending} onClick={() => remind.mutate()}>Remind {ids.length}</Btn>}<div className="weeknav"><button className="btn ghost icon-only" onClick={() => setWeek(addDays(week, -7))} aria-label="Previous week"><Icon name="left" /></button>
        <span>Week of {fmtDate(week)}</span><button className="btn ghost icon-only" onClick={() => setWeek(addDays(week, 7))} aria-label="Next week"><Icon name="right" /></button></div></>} />
      {q.isLoading ? <Skeleton /> : q.error ? <Banner kind="error">{(q.error as Error).message}</Banner> : d!.no_data ? <Card><Empty icon="users" title="No employees in scope">Nobody reports to you for this week.</Empty></Card> : <>
        <div className="stats">
          <Stat label="Compliance" value={d!.compliance == null ? '—' : `${Math.round(d!.compliance * 100)}%`} tone={d!.compliance != null && d!.compliance >= 0.9 ? 'good' : 'warn'} />
          <Stat label="Submitted" value={`${d!.completed} / ${d!.eligible}`} />
          <Stat label="Overdue" value={d!.counts.overdue ?? 0} tone={(d!.counts.overdue ?? 0) > 0 ? 'bad' : 'good'} />
          <Stat label="Late" value={d!.counts.late ?? 0} /></div>
        <Card pad={false} title="People"><div className="tablewrap"><table><thead><tr><th scope="col"><span className="sr">Select</span></th><th scope="col">Employee</th><th scope="col">State</th><th scope="col">Deadline</th></tr></thead>
          <tbody>{d!.rows.map((r) => <tr key={r.employee}><td>{['overdue', 'not_started', 'draft', 'extended'].includes(r.state) && r.employee_id &&
            <input type="checkbox" aria-label={`Select ${r.name} for reminder`} checked={!!sel[r.employee_id]} onChange={(e) => setSel({...sel, [r.employee_id!]: e.target.checked})} />}</td><th scope="row"><span className="cell-who"><Avatar name={r.name} /><span>{r.name}<small>{r.employee}</small></span></span></th>
            <td><Tone kind={KIND[r.state] ?? 'mute'}><span aria-hidden="true">{ICON[r.state] ?? '•'}</span>{r.state.replaceAll('_', ' ')}{r.late ? ' · late' : ''}</Tone></td>
            <td className="muted">{r.deadline ? new Date(r.deadline).toLocaleString() : ''}</td></tr>)}</tbody></table></div></Card></>}
    </>);
}
