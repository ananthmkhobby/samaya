import {useEffect, useRef, useState, type FormEvent} from 'react';
import {useQueryClient} from '@tanstack/react-query';
import {ApiError, post} from '../api/client';
import type {Proposal} from '../api/types';
import {Banner, Btn, Card, Field, Icon, PageHeader} from '../components/kit';
import {dayLabel, fmtDate, fmtHM} from '../util';

type Msg = {id: string; role: 'user' | 'assistant'; content: string; events?: any[]};
const SUGGEST = ['Log 4 hours on P00 Task 1 this week', 'How many hours am I short this week?', 'Submit my timesheet'];

export function AskPage() {
  const [conv, setConv] = useState<string | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({block: 'end'}); }, [msgs]);

  const send = async (content: string) => {
    content = content.trim(); if (!content) return;
    setBusy(true); setErr(''); setText('');
    try {
      let id = conv;
      if (!id) { id = (await post<{id: string}>('/assistant/conversations/', {})).id; setConv(id); }
      setMsgs((m) => [...m, {id: 'u' + Date.now(), role: 'user', content}]);
      const r = await post<{message: Msg; events: any[]}>(`/assistant/conversations/${id}/messages/`, {content});
      setMsgs((m) => [...m, {...r.message, events: r.events}]);
    } catch (ex) { setErr(ex instanceof ApiError ? ex.message : 'Something went wrong'); } finally { setBusy(false); }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); send(text); };

  return (
    <><PageHeader title="Ask Samaya" subtitle="Describe what you want in plain language. I prepare the change; nothing is saved until you confirm." />
      <Card pad={false}>
        <div className="chatlog" role="log" aria-live="polite" aria-relevant="additions">
          {msgs.length === 0 && <div className="empty"><div className="empty-ico"><Icon name="sparkles" size={26} /></div><strong>What would you like to do?</strong>
            <p>Try one of these:</p><div className="head-actions" style={{justifyContent: 'center'}}>{SUGGEST.map((s) => <Btn key={s} className="sm" onClick={() => send(s)}>{s}</Btn>)}</div></div>}
          {msgs.map((m) => (
            <div key={m.id} className={`msg ${m.role}`}><span className="sr">{m.role === 'user' ? 'You' : 'Samaya'}: </span>{m.content}
              {m.events?.map((ev, i) => ev.type === 'proposal' ? <ProposalCard key={i} p={ev.proposal} />
                : ev.type === 'clarification' ? <Clarify key={i} d={ev.data ?? ev} /> : null)}</div>))}
          <div ref={end} />
        </div>
        {err && <div style={{padding: '0 14px'}}><Banner kind="error">{err}</Banner></div>}
        <form onSubmit={submit} className="composer"><label className="sr" htmlFor="q">Message</label>
          <input id="q" value={text} maxLength={1000} onChange={(e) => setText(e.target.value)} placeholder="Ask or request a change…" autoComplete="off" />
          <Btn variant="primary" icon="send" disabled={busy || !text.trim()}>{busy ? 'Thinking…' : 'Send'}</Btn></form>
      </Card></>);
}

function Clarify({d}: {d: any}) {
  return (
    <div className="proposal" role="group" aria-label="Clarification needed">
      {d.message && <p>{d.message}</p>}
      {d.problems?.map((p: any, i: number) => <div key={i}><p>I couldn't uniquely match “{p.task}”.</p>
        {p.candidates?.length > 0 && <ul>{p.candidates.map((c: any) => <li key={c.id}>{c.name}</li>)}</ul>}</div>)}
      {d.candidates && !d.problems && <ul>{d.candidates.map((c: any) => <li key={c.code}>{c.code} – {c.name}</li>)}</ul>}
      <p className="muted small">Reply with more detail (for example the exact task name, or “add” / “replace”).</p>
    </div>);
}

function ProposalCard({p}: {p: Proposal}) {
  const qc = useQueryClient();
  const [state, setState] = useState<string>(p.state ?? 'awaiting_confirmation');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const key = useRef(crypto.randomUUID().replaceAll('-', ''));       // stable per card: double-click / retry = same confirm
  const done = state !== 'awaiting_confirmation' && state !== 'proposed';
  const act = async (kind: 'confirm' | 'cancel') => {
    setBusy(true); setErr('');
    try {
      const r = await post<any>(`/assistant/actions/${p.proposal_id}/${kind}/`, kind === 'confirm' ? {reason} : {}, kind === 'confirm' ? key.current : undefined);
      setState(r.state ?? (kind === 'confirm' ? 'succeeded' : 'cancelled'));
      if (kind === 'confirm') { await qc.invalidateQueries({queryKey: ['sheet']}); qc.invalidateQueries({queryKey: ['tasks']}); }
    } catch (ex) { setErr(ex instanceof ApiError ? ex.message : 'Failed'); } finally { setBusy(false); }
  };
  const by = new Map<string, number>();
  p.entries?.forEach((e) => by.set(e.work_date, (by.get(e.work_date) ?? 0) + e.minutes));
  return (
    <div className="proposal" role="group" aria-label="Proposed change">
      <strong><Icon name="sparkles" size={16} /> Proposed change</strong>
      <p>{p.summary}</p>
      {p.week_start && <p className="muted small">Week of {fmtDate(p.week_start)}</p>}
      {by.size > 0 && <div className="head-actions" style={{margin: '6px 0'}}>{[...by.entries()].map(([d, m]) => <span key={d} className="pill pill-mute">{dayLabel(d)} · {fmtHM(m)}</span>)}</div>}
      {p.before && p.after && <p className="small">Booked {fmtHM(p.before.booked_minutes)} → <strong>{fmtHM(p.after.booked_minutes)}</strong> · shortage {fmtHM(p.after.shortage_minutes)} · overtime {fmtHM(p.after.overtime_minutes)}</p>}
      {p.warnings.map((w, i) => <Banner key={i} kind="warn">{w}</Banner>)}
      {p.blocking_errors.map((w, i) => <Banner key={i} kind="error">{w}</Banner>)}
      {err && <Banner kind="error">{err}</Banner>}
      {done ? <p role="status"><strong>{state === 'succeeded' ? '✓ Applied' : state === 'cancelled' ? 'Cancelled' : state === 'expired' ? 'Expired — ask again for a fresh preview' : state}</strong></p> : <>
        {p.required_reason && <Field label="Reason"><input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} placeholder="Required for this change" /></Field>}
        <div className="head-actions">
          <Btn variant="primary" icon="check" disabled={busy || !p.confirmable || p.blocking_errors.length > 0 || (p.required_reason && !reason.trim())} onClick={() => act('confirm')}>Confirm</Btn>
          <Btn disabled={busy} onClick={() => act('cancel')}>Cancel</Btn></div>
        <p className="muted small">Expires {new Date(p.expires_at).toLocaleTimeString()}.</p></>}
    </div>);
}
