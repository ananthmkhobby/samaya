import {useState, type FormEvent} from 'react';
import {useAuth} from '../auth';
import {post} from '../api/client';
import {Avatar, Banner, Btn, Card, Field, PageHeader, useAction} from '../components/kit';

export function Profile() {
  const {me} = useAuth();
  const [cur, setCur] = useState(''); const [pw, setPw] = useState(''); const [pw2, setPw2] = useState(''); const [err, setErr] = useState('');
  const change = useAction(() => post('/auth/change-password/', {current: cur, password: pw}), {ok: 'Password changed.', onDone: () => { setCur(''); setPw(''); setPw2(''); }});
  const submit = (e: FormEvent) => { e.preventDefault(); if (pw !== pw2) return setErr('Passwords do not match.'); setErr(''); change.mutate(); };
  return (
    <><PageHeader title="Profile" subtitle="Your account and security." />
      <div className="grid2">
        <Card title="Account"><div className="cell-who" style={{marginBottom: 14}}><Avatar name={me!.email} size={48} /><div><strong>{me!.name ?? me!.email}</strong><small>{me!.email}</small></div></div>
          <dl className="kv"><dt>Roles</dt><dd>{me!.roles.length ? me!.roles.join(', ') : 'employee'}</dd></dl>
          <p className="muted small">Profile fields such as name, joining date and reporting line are managed by your manager or an administrator.</p></Card>
        <Card title="Change password"><form onSubmit={submit}>
          {err && <Banner kind="error">{err}</Banner>}
          <Field label="Current password"><input type="password" autoComplete="current-password" required value={cur} onChange={(e) => setCur(e.target.value)} /></Field>
          <Field label="New password" hint="At least 12 characters."><input type="password" autoComplete="new-password" minLength={12} required value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
          <Field label="Confirm new password"><input type="password" autoComplete="new-password" required value={pw2} onChange={(e) => setPw2(e.target.value)} /></Field>
          <Btn variant="primary" disabled={change.isPending}>Update password</Btn></form></Card>
      </div></>);
}
