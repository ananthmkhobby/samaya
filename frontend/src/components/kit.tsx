import {createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode} from 'react';
import {useMutation, useQueryClient, type QueryKey} from '@tanstack/react-query';
import {ApiError} from '../api/client';

/* ---------- icons (inline SVG, 24px stroke set) ---------- */
const P: Record<string, string> = {
  home: 'M3 11l9-8 9 8M5 10v10h14V10',
  clock: 'M12 7v5l3 2M21 12a9 9 0 11-18 0 9 9 0 0118 0z',
  history: 'M3 12a9 9 0 109-9 9 9 0 00-7 3.4M3 4v4h4M12 8v4l3 2',
  sparkles: 'M12 3l1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8zM19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z',
  bell: 'M6 8a6 6 0 1112 0c0 7 3 8 3 8H3s3-1 3-8M10 20a2 2 0 004 0',
  check: 'M5 12l5 5L20 7',
  inbox: 'M3 13l3-8h12l3 8M3 13v6h18v-6M3 13h5l1 3h6l1-3h5',
  users: 'M16 20v-1a4 4 0 00-4-4H7a4 4 0 00-4 4v1M9.5 11a3.5 3.5 0 100-7 3.5 3.5 0 000 7zM21 20v-1a4 4 0 00-3-3.9M16 4.1a3.5 3.5 0 010 6.8',
  folder: 'M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z',
  layers: 'M12 3l9 5-9 5-9-5zM3 13l9 5 9-5M3 17.5l9 5 9-5',
  calendar: 'M4 6h16v14H4zM4 10h16M8 3v4M16 3v4',
  building: 'M4 21V4a1 1 0 011-1h9a1 1 0 011 1v17M15 9h4a1 1 0 011 1v11M3 21h18M8 8h3M8 12h3M8 16h3',
  shield: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z',
  key: 'M14 10a4 4 0 11-3.5 6L3 18v-3l1-1H6v-2h2l2.5-2.5A4 4 0 0114 10zM16 8h.01',
  chart: 'M4 20V4M4 20h16M8 16v-5M12 16V8M16 16v-3M20 16V6',
  logout: 'M9 4H5a2 2 0 00-2 2v12a2 2 0 002 2h4M16 8l4 4-4 4M20 12H9',
  plus: 'M12 5v14M5 12h14',
  search: 'M11 4a7 7 0 100 14 7 7 0 000-14zM21 21l-4.3-4.3',
  x: 'M6 6l12 12M18 6L6 18',
  menu: 'M4 6h16M4 12h16M4 18h16',
  left: 'M15 6l-6 6 6 6',
  right: 'M9 6l6 6-6 6',
  pencil: 'M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4',
  mail: 'M3 6h18v12H3zM3 7l9 6 9-6',
  user: 'M12 12a4 4 0 100-8 4 4 0 000 8zM4 21a8 8 0 0116 0',
  ban: 'M12 3a9 9 0 100 18 9 9 0 000-18zM5.6 5.6l12.8 12.8',
  download: 'M12 4v11M7 11l5 5 5-5M5 20h14',
  lock: 'M6 11h12v9H6zM8 11V8a4 4 0 018 0v3',
  alert: 'M12 3l10 18H2zM12 10v5M12 18h.01',
  info: 'M12 3a9 9 0 100 18 9 9 0 000-18zM12 11v6M12 7.5h.01',
  send: 'M21 3L3 11l7 3 3 7zM10 14l11-11',
  trash: 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3',
  swap: 'M7 4L3 8l4 4M3 8h14M17 20l4-4-4-4M21 16H7',
  undo: 'M9 14L4 9l5-5M4 9h10a6 6 0 010 12h-3',
};
export function Icon({name, size = 18}: {name: string; size?: number}) {
  return <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={P[name] ?? P.info} /></svg>;
}

/* ---------- toasts ---------- */
type Toast = {id: number; kind: 'ok' | 'error' | 'info'; text: string};
const ToastCtx = createContext<(kind: Toast['kind'], text: string) => void>(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastProvider({children}: {children: ReactNode}) {
  const [list, setList] = useState<Toast[]>([]);
  const box = useRef<HTMLDivElement>(null);
  // A modal <dialog> (drawer) lives in the browser's top layer and would hide toasts; promoting the toast box to the top layer keeps messages visible.
  useEffect(() => { const b = box.current as (HTMLDivElement & {showPopover?: () => void; hidePopover?: () => void}) | null;
    if (!b?.showPopover) return; try { if (list.length) { b.hidePopover?.(); b.showPopover(); } else b.hidePopover?.(); } catch { /* unsupported: fall back to normal stacking */ } }, [list]);
  const push = useCallback((kind: Toast['kind'], text: string) => {
    const id = Date.now() + Math.random();
    setList((l) => [...l, {id, kind, text}]);
    setTimeout(() => setList((l) => l.filter((t) => t.id !== id)), kind === 'error' ? 7000 : 4000);
  }, []);
  return (<ToastCtx.Provider value={push}>{children}
    <div ref={box} {...{popover: 'manual'}} className="toasts" role="region" aria-label="Notifications" aria-live="polite">
      {list.map((t) => <div key={t.id} className={`toast toast-${t.kind}`}><Icon name={t.kind === 'ok' ? 'check' : t.kind === 'error' ? 'alert' : 'info'} />{t.text}</div>)}
    </div></ToastCtx.Provider>);
}

/** mutation + toast + cache invalidation in one place */
export function useAction<V = void, R = unknown>(fn: (v: V) => Promise<R>, o: {ok?: string | ((r: R) => string); invalidate?: QueryKey[]; onDone?: (r: R) => void; onError?: (e: unknown) => void} = {}) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: fn,
    onSuccess: (r) => { if (o.ok) toast('ok', typeof o.ok === 'function' ? o.ok(r) : o.ok); o.invalidate?.forEach((k) => qc.invalidateQueries({queryKey: k})); o.onDone?.(r); },
    onError: (e) => { toast('error', errText(e)); o.onError?.(e); },
  });
}
const FIELD_LABEL: Record<string, string> = {number: 'Employee number', email: 'Work email', name: 'Full name', joining_date: 'Joining date', employment_type: 'Employment type',
  designation: 'Designation', weekly_minutes: 'Weekly hours', org_unit_id: 'Department', manager_id: 'Reporting manager'};
const CODE_TEXT: Record<string, string> = {required: 'is required', duplicate: 'is already used by someone else', blank: 'cannot be empty', invalid: 'is not valid'};
/** Server field errors -> {field: sentence}, e.g. {email: 'Work email is already used by someone else.'} */
export function fieldMessages(e: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (!(e instanceof ApiError)) return out;
  for (const [k, v] of Object.entries(e.fieldErrors ?? {})) {
    const raw = (Array.isArray(v) ? v : [v]).map(String)[0] ?? 'is not valid';
    const label = FIELD_LABEL[k] ?? k.replaceAll('_', ' ');
    const t = CODE_TEXT[raw];
    out[k] = t ? `${label} ${t}.` : raw.toLowerCase().startsWith(label.toLowerCase()) ? raw : `${label}: ${raw}`;
  }
  return out;
}
export function errText(e: unknown): string {
  if (e instanceof ApiError) {
    const fe = Object.values(fieldMessages(e)).join(' ');
    return fe || e.message;
  }
  return 'Something went wrong. Please try again.';
}

/* ---------- layout primitives ---------- */
export const PageHeader = ({title, subtitle, actions}: {title: string; subtitle?: ReactNode; actions?: ReactNode}) => (
  <header className="page-head"><div><h1>{title}</h1>{subtitle && <p className="sub">{subtitle}</p>}</div>{actions && <div className="head-actions">{actions}</div>}</header>);

export const Card = ({title, actions, children, pad = true, className = ''}: {title?: ReactNode; actions?: ReactNode; children: ReactNode; pad?: boolean; className?: string}) => (
  <section className={`card ${className}`}>{(title || actions) && <div className="card-head"><h2>{title}</h2><div>{actions}</div></div>}<div className={pad ? 'card-body' : ''}>{children}</div></section>);

export const Stat = ({label, value, hint, tone}: {label: string; value: ReactNode; hint?: string; tone?: 'good' | 'bad' | 'warn'}) => (
  <div className={`stat ${tone ? 'tone-' + tone : ''}`}><span className="stat-label">{label}</span><strong className="stat-value">{value}</strong>{hint && <span className="stat-hint">{hint}</span>}</div>);

export const Empty = ({icon = 'inbox', title, children}: {icon?: string; title: string; children?: ReactNode}) => (
  <div className="empty"><div className="empty-ico"><Icon name={icon} size={26} /></div><strong>{title}</strong>{children && <p>{children}</p>}</div>);

export const Skeleton = ({rows = 4}: {rows?: number}) => (
  <div className="skeleton-wrap" role="status" aria-label="Loading">{Array.from({length: rows}, (_, i) => <div key={i} className="skeleton" style={{width: `${100 - i * 9}%`}} />)}</div>);

export function Tone({kind, children}: {kind: 'ok' | 'warn' | 'bad' | 'info' | 'mute'; children: ReactNode}) { return <span className={`pill pill-${kind}`}>{children}</span>; }

export const Banner = ({kind = 'info', children}: {kind?: 'error' | 'warn' | 'ok' | 'info'; children: ReactNode}) => (
  <div className={`banner banner-${kind}`} role={kind === 'error' ? 'alert' : 'status'}><Icon name={kind === 'ok' ? 'check' : kind === 'info' ? 'info' : 'alert'} /><div>{children}</div></div>);

export function Field({label, hint, error, required, children}: {label: string; hint?: string; error?: string; required?: boolean; children: ReactNode}) {
  return <label className={`field${error ? ' has-error' : ''}`}><span>{label}{required && <b className="req" aria-hidden="true"> *</b>}</span>{children}
    {error ? <small className="field-error" role="alert"><Icon name="alert" size={14} /> {error}</small> : hint && <small>{hint}</small>}</label>;
}

export function Avatar({name, size = 32}: {name: string; size?: number}) {
  const ini = name.split(/[\s@.]+/).filter(Boolean).slice(0, 2).map((s) => s[0]!.toUpperCase()).join('');
  let h = 0; for (const c of name) h = (h * 31 + c.charCodeAt(0)) % 360;
  return <span className="avatar" style={{width: size, height: size, background: `hsl(${h} 50% 32%)`, fontSize: size * 0.4}} aria-hidden="true">{ini}</span>;
}

/** Native <dialog> drawer: focus trap, Esc to close and inert background come from the platform. */
export function Drawer({open, onClose, title, children, footer}: {open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { const d = ref.current; if (!d) return; if (open && !d.open) d.showModal(); if (!open && d.open) d.close(); }, [open]);
  return (
    <dialog ref={ref} className="drawer" onClose={onClose} onClick={(e) => { if (e.target === ref.current) onClose(); }} aria-labelledby="dlg-t">
      {open && <><div className="drawer-head"><h2 id="dlg-t">{title}</h2><button className="btn ghost icon-only" onClick={onClose} aria-label="Close"><Icon name="x" /></button></div>
        <div className="drawer-body">{children}</div>{footer && <div className="drawer-foot">{footer}</div>}</>}
    </dialog>);
}

export function Confirm({open, title, children, confirmLabel = 'Confirm', danger, busy, onConfirm, onClose}:
  {open: boolean; title: string; children: ReactNode; confirmLabel?: string; danger?: boolean; busy?: boolean; onConfirm: () => void; onClose: () => void}) {
  return <Drawer open={open} onClose={onClose} title={title} footer={<><button className="btn" onClick={onClose}>Cancel</button>
    <button className={`btn ${danger ? 'danger' : 'primary'}`} disabled={busy} onClick={onConfirm}>{confirmLabel}</button></>}>{children}</Drawer>;
}

export const Btn = ({icon, children, variant = '', ...p}: React.ButtonHTMLAttributes<HTMLButtonElement> & {icon?: string; variant?: 'primary' | 'ghost' | 'danger' | ''}) =>
  <button {...p} className={`btn ${variant} ${p.className ?? ''}`}>{icon && <Icon name={icon} size={16} />}{children}</button>;

export function Tabs<T extends string>({value, onChange, items}: {value: T; onChange: (v: T) => void; items: {id: T; label: string}[]}) {
  return <div className="tabs" role="tablist">{items.map((i) => <button key={i.id} role="tab" aria-selected={value === i.id} className={value === i.id ? 'on' : ''} onClick={() => onChange(i.id)}>{i.label}</button>)}</div>;
}
