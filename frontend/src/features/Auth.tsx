import {useState, type FormEvent} from 'react';
import {Link, Navigate, useNavigate, useSearchParams} from 'react-router-dom';
import {useAuth} from '../auth';
import {ApiError, post} from '../api/client';
import {Banner, Btn, Field, Icon} from '../components/kit';

function Frame({children}: {children: React.ReactNode}) {
  return (
    <div className="auth">
      <aside className="auth-art" aria-hidden="true">
        <div className="logo" style={{padding: 0}}><i>S</i>samaya</div>
        <div><h2>Time, accounted for. Calmly.</h2><p>Weekly timesheets, approvals and compliance, built around how people actually work.</p>
          <ul><li><Icon name="check" />Leave- and holiday-aware expected hours</li><li><Icon name="sparkles" />Book time in plain language, confirm before it saves</li>
            <li><Icon name="shield" />Role-scoped access with a tamper-evident audit trail</li></ul></div>
        <small style={{color: '#9aa6e8'}}>© Samaya</small>
      </aside>
      <main className="auth-form">{children}</main>
    </div>);
}
const msg = (e: unknown) => e instanceof ApiError ? Object.values(e.fieldErrors ?? {}).flat().join(' ') || e.message : 'Something went wrong';

export function Login() {
  const {me, login} = useAuth();
  const [email, setEmail] = useState(''); const [password, setPassword] = useState('');
  const [error, setError] = useState(''); const [busy, setBusy] = useState(false);
  if (me) return <Navigate to="/" replace />;
  const submit = async (e: FormEvent) => { e.preventDefault(); setBusy(true); setError('');
    try { await login(email, password); } catch (err) { setError(msg(err)); } finally { setBusy(false); } };
  return (
    <Frame><form onSubmit={submit} aria-labelledby="t">
      <h1 id="t">Welcome back</h1><p className="sub muted" style={{marginBottom: 22}}>Sign in to your Samaya workspace.</p>
      {error && <Banner kind="error">{error}</Banner>}
      <Field label="Email"><input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
      <Field label="Password"><input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
      <Btn variant="primary" disabled={busy} style={{width: '100%'}}>{busy ? 'Signing in…' : 'Sign in'}</Btn>
      <p className="small" style={{marginTop: 14}}><Link to="/forgot">Forgot your password?</Link></p>
      <p className="muted small">Accounts are invite-only. Five failed attempts lock sign-in for 15 minutes.</p>
    </form></Frame>);
}

export function Forgot() {
  const [email, setEmail] = useState(''); const [sent, setSent] = useState(false); const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => { e.preventDefault(); setBusy(true); try { await post('/auth/forgot/', {email}); } catch { /* same UX either way */ } setSent(true); setBusy(false); };
  return (
    <Frame><form onSubmit={submit}>
      <h1>Reset your password</h1>
      {sent ? <Banner kind="ok">If an active account exists for that email, a reset link is on its way. The link works once and expires in 3 days.</Banner> : <>
        <p className="sub muted" style={{marginBottom: 20}}>Enter your work email and we will send a reset link.</p>
        <Field label="Email"><input type="email" required autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <Btn variant="primary" disabled={busy} style={{width: '100%'}}>Send reset link</Btn></>}
      <p className="small" style={{marginTop: 14}}><Link to="/login">Back to sign in</Link></p>
    </form></Frame>);
}

export function SetPassword() {
  const [q] = useSearchParams(); const nav = useNavigate();
  const [pw, setPw] = useState(''); const [pw2, setPw2] = useState(''); const [err, setErr] = useState(''); const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => { e.preventDefault(); setErr('');
    if (pw !== pw2) return setErr('Passwords do not match.');
    setBusy(true);
    try { await post('/auth/set-password/', {uid: q.get('uid'), token: q.get('token'), password: pw}); nav('/login', {replace: true}); } catch (ex) { setErr(msg(ex)); } finally { setBusy(false); } };
  return (
    <Frame><form onSubmit={submit}>
      <h1>Set your password</h1><p className="sub muted" style={{marginBottom: 20}}>Choose a strong password to activate your account.</p>
      {err && <Banner kind="error">{err}</Banner>}
      <Field label="New password" hint="At least 12 characters. Avoid common or all-numeric passwords."><input type="password" autoComplete="new-password" required minLength={12} value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
      <Field label="Confirm password"><input type="password" autoComplete="new-password" required value={pw2} onChange={(e) => setPw2(e.target.value)} /></Field>
      <Btn variant="primary" disabled={busy} style={{width: '100%'}}>Save password</Btn>
    </form></Frame>);
}
