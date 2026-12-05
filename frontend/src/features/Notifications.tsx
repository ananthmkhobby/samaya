import {useQuery, useQueryClient} from '@tanstack/react-query';
import {Link} from 'react-router-dom';
import {get, post} from '../api/client';
import type {Notification, Page} from '../api/types';
import {Btn, Card, Empty, PageHeader, Skeleton, useAction} from '../components/kit';

export function NotificationsPage() {
  const qc = useQueryClient();
  const q = useQuery({queryKey: ['notifs'], queryFn: () => get<Page<Notification>>('/notifications/')});
  const read = useAction((id: string) => post(`/notifications/${id}/read/`), {invalidate: [['notifs']]});
  const unread = q.data?.results.filter((n) => !n.read) ?? [];
  const all = useAction(async () => { await Promise.all(unread.map((n) => post(`/notifications/${n.id}/read/`))); }, {ok: 'All marked as read.', onDone: () => qc.invalidateQueries({queryKey: ['notifs']})});
  return (
    <><PageHeader title="Notifications" subtitle={unread.length ? `${unread.length} unread` : 'You are all caught up.'}
      actions={unread.length > 0 && <Btn icon="check" onClick={() => all.mutate()}>Mark all read</Btn>} />
      <Card pad={false}>{q.isLoading ? <Skeleton /> : q.data!.results.length === 0 ? <Empty icon="bell" title="Nothing here yet">Reminders, approvals and returns will show up here.</Empty> :
        <ul className="notes">{q.data!.results.map((n) => (
          <li key={n.id} className={n.read ? '' : 'unread'}><span className={`dot ${n.read ? 'read' : ''}`} aria-label={n.read ? 'read' : 'unread'} />
            <div style={{flex: 1}}><strong>{n.title}</strong><p className="muted" style={{margin: '2px 0'}}>{n.body}</p>
              <small className="muted">{new Date(n.created_at).toLocaleString()}</small>
              {n.deep_link?.startsWith('/') && <> · <Link to={n.deep_link}>Open</Link></>}</div>
            {!n.read && <Btn className="sm" onClick={() => read.mutate(n.id)}>Mark read</Btn>}</li>))}</ul>}</Card></>);
}
