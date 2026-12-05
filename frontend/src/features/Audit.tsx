import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {get} from '../api/client';
import type {Page} from '../api/types';
import {Banner, Card, Empty, Icon, PageHeader, Skeleton} from '../components/kit';

type Ev = {id: number; at: string; actor_id: string | null; action: string; object_type: string; object_id: string};

export function AuditPage() {
  const [action, setAction] = useState('');
  const q = useQuery({queryKey: ['audit', action], queryFn: () => get<Page<Ev>>('/audit/' + (action ? `?action=${encodeURIComponent(action)}` : ''))});
  const v = useQuery({queryKey: ['audit-verify'], queryFn: () => get<{intact: boolean; first_broken_id: number | null}>('/audit/verify/')});
  return (
    <><PageHeader title="Audit log" subtitle="Append-only, hash-chained record of every sensitive action." />
      {v.data && (v.data.intact ? <Banner kind="ok">Hash chain verified intact — no event has been altered or removed.</Banner> : <Banner kind="error">Chain broken at event {v.data.first_broken_id}. Investigate immediately.</Banner>)}
      <div className="toolbar"><div className="search grow"><Icon name="search" /><input aria-label="Filter by action" value={action} onChange={(e) => setAction(e.target.value)} placeholder="Filter by exact action, e.g. timesheet.approve" /></div></div>
      <Card pad={false}>{q.isLoading ? <Skeleton /> : q.data!.results.length === 0 ? <Empty icon="shield" title="No events match" /> :
        <div className="tablewrap"><table><thead><tr><th scope="col">#</th><th scope="col">When</th><th scope="col">Action</th><th scope="col">Object</th><th scope="col">Actor</th></tr></thead>
          <tbody>{q.data!.results.map((e) => <tr key={e.id}><td className="mono">{e.id}</td><td>{new Date(e.at).toLocaleString()}</td><td><span className="pill pill-mute mono">{e.action}</span></td>
            <td>{e.object_type} <span className="mono muted">{String(e.object_id).slice(0, 8)}</span></td><td className="mono muted">{e.actor_id?.slice(0, 8) ?? 'system'}</td></tr>)}</tbody></table></div>}</Card></>);
}
