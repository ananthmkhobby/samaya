import {Tone} from './kit';
import {STATUS_LABEL} from '../util';
const KIND: Record<string, 'ok' | 'warn' | 'bad' | 'info' | 'mute'> = {approved: 'ok', locked: 'ok', submitted: 'warn', returned: 'bad', draft: 'mute', reopened: 'info', not_started: 'mute'};
const ICON: Record<string, string> = {approved: '✓', locked: '🔒', submitted: '⏳', returned: '↩', draft: '✎', reopened: '↺', not_started: '○'};
/** Status is conveyed by text AND a symbol, never colour alone. */
export const StatusBadge = ({status}: {status: string}) => <Tone kind={KIND[status] ?? 'mute'}><span aria-hidden="true">{ICON[status] ?? '•'}</span>{STATUS_LABEL[status] ?? status}</Tone>;
