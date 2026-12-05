import {useQuery} from '@tanstack/react-query';
import {Link} from 'react-router-dom';
import {get} from '../api/client';
import {Card, Empty, PageHeader, Skeleton} from '../components/kit';
import {StatusBadge} from '../components/ui';
import {fmtDate} from '../util';
import {useAuth} from '../auth';

type Row = {id: string; employee_id: string; week_start: string; status: string; revision: number};

export function HistoryPage() {
  const {me} = useAuth();
  const q = useQuery({queryKey: ['history'], queryFn: () => get<Row[]>('/timesheets/')});
  const mine = (q.data ?? []).filter((r) => r.employee_id === me?.employee_id);
  return (
    <><PageHeader title="History" subtitle="Your weekly timesheets, newest first." />
      <Card pad={false}>{q.isLoading ? <Skeleton /> : mine.length === 0 ? <Empty icon="history" title="No timesheets yet">Open this week's timesheet to get started.</Empty> :
        <div className="tablewrap"><table><thead><tr><th scope="col">Week of</th><th scope="col">Status</th><th scope="col">Revision</th><th scope="col"><span className="sr">Open</span></th></tr></thead>
          <tbody>{mine.map((r) => <tr key={r.id}><th scope="row">{fmtDate(r.week_start)}</th><td><StatusBadge status={r.status} /></td><td>{r.revision}</td>
            <td className="num"><Link to="/me/timesheet" state={{week: r.week_start}}>View</Link></td></tr>)}</tbody></table></div>}</Card></>);
}
