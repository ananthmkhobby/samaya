const pad = (n: number) => String(n).padStart(2, '0');
export const iso = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const parseISO = (s: string) => { const [y, m, d] = s.split('-').map(Number); return new Date(y!, m! - 1, d!); };
export const addDays = (s: string, n: number) => { const d = parseISO(s); d.setDate(d.getDate() + n); return iso(d); };
export const mondayOf = (d = new Date()) => { const x = new Date(d); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return iso(x); };
export const fmtHM = (m: number) => `${Math.floor(m / 60)}:${pad(m % 60)}`;
const DAY = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
export const dayLabel = (s: string) => `${DAY[(parseISO(s).getDay() + 6) % 7]} ${parseISO(s).getDate()}`;
export const fmtDate = (s: string) => parseISO(s).toLocaleDateString(undefined, {day: 'numeric', month: 'short', year: 'numeric'});

/** "8", "7.5", "7,5", "7:30" -> minutes; "" -> 0; invalid -> null */
export function parseDuration(raw: string): number | null {
  const s = raw.trim().replace(',', '.');
  if (s === '') return 0;
  let m: number;
  if (/^\d{1,2}:\d{1,2}$/.test(s)) { const [h, mm] = s.split(':').map(Number); if (mm! > 59) return null; m = h! * 60 + mm!; }
  else if (/^\d+(\.\d+)?$/.test(s)) m = Math.round(parseFloat(s) * 60);
  else return null;
  return m > 1440 ? null : m;
}
export const STATUS_LABEL: Record<string, string> = {draft: 'Draft', submitted: 'Submitted', returned: 'Returned', approved: 'Approved',
  locked: 'Locked', reopened: 'Reopened', not_started: 'Not started'};
