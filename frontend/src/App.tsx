import {useEffect, useState} from 'react';
import {Navigate, NavLink, Outlet, Route, Routes, useLocation} from 'react-router-dom';
import {useQuery} from '@tanstack/react-query';
import {useAuth} from './auth';
import {get} from './api/client';
import type {Page, Notification} from './api/types';
import {Avatar, Icon, Skeleton} from './components/kit';
import {Forgot, Login, SetPassword} from './features/Auth';
import {Dashboard} from './features/Dashboard';
import {Profile} from './features/Profile';
import {TimesheetPage} from './features/Timesheet';
import {HistoryPage} from './features/History';
import {ApprovalsPage} from './features/Approvals';
import {TeamPage} from './features/Team';
import {DelegationsPage} from './features/Delegations';
import {AskPage} from './features/Ask';
import {NotificationsPage} from './features/Notifications';
import {AuditPage} from './features/Audit';
import {ReportsPage} from './features/Reports';
import {ProjectEffortPage} from './features/ProjectEffort';
import {EmployeesPage} from './features/admin/Employees';
import {ProjectsPage} from './features/admin/Projects';
import {AllocationsPage} from './features/admin/Allocations';
import {CalendarPage} from './features/admin/Calendar';
import {OrganisationPage} from './features/admin/Organisation';
import {RolesPage} from './features/admin/Roles';

const ROLE_LABEL: Record<string, string> = {admin: 'Administrator', manager: 'Manager', project_manager: 'Project manager', finance: 'Finance', employee: 'Employee'};

function Shell() {
  const {me, loading, logout, has} = useAuth();
  const [open, setOpen] = useState(false);
  const [menu, setMenu] = useState(false);
  const loc = useLocation();
  useEffect(() => { setOpen(false); setMenu(false); document.getElementById('main')?.focus(); }, [loc.pathname]);
  const notifs = useQuery({queryKey: ['notifs'], enabled: !!me, refetchInterval: 60_000, queryFn: () => get<Page<Notification>>('/notifications/')});
  if (loading) return <div className="content"><Skeleton rows={6} /></div>;
  if (!me) return <Navigate to="/login" replace />;
  if (!me.employee_id) return <main className="auth-form"><div><h1>No employee profile</h1><p className="muted">Your account is not linked to an active employee. Contact an administrator.</p>
    <button className="btn" onClick={logout}>Sign out</button></div></main>;
  const admin = has('admin'), mgr = has('manager') || admin, fin = has('finance'), pm = has('project_manager');
  const n = notifs.data?.unread ?? 0;
  const L = ({to, icon, children, badge}: {to: string; icon: string; children: string; badge?: number}) =>
    <NavLink to={to}><Icon name={icon} />{children}{!!badge && <span className="badge-n" aria-label={`${badge} unread`}>{badge}</span>}</NavLink>;
  const topRole = admin ? 'admin' : mgr ? 'manager' : fin ? 'finance' : pm ? 'project_manager' : 'employee';
  return (
    <div className="app">
      <a className="skip" href="#main">Skip to content</a>
      <nav className={`side ${open ? 'open' : ''}`} aria-label="Main">
        <div className="logo"><i>S</i>samaya</div>
        <L to="/dashboard" icon="home">Dashboard</L>
        <L to="/me/timesheet" icon="clock">My timesheet</L>
        <L to="/me/history" icon="history">History</L>
        <L to="/ask" icon="sparkles">Ask Samaya</L>
        <L to="/notifications" icon="bell" badge={n}>Notifications</L>
        {mgr && <><h3>Manage</h3><L to="/manager/approvals" icon="check">Approvals</L><L to="/manager/team" icon="users">Team compliance</L>
          <L to="/manager/delegations" icon="swap">Delegations</L></>}
        {(mgr || fin || pm) && <><h3>Insight</h3><L to="/reports" icon="chart">Reports &amp; exports</L>{(pm || fin || admin) && <L to="/project/effort" icon="chart">Project effort</L>}</>}
        {(mgr || pm) && <><h3>Administration</h3>
          <L to="/manage/employees" icon="user">People</L><L to="/manage/projects" icon="folder">Projects &amp; tasks</L>
          {mgr && <><L to="/manage/allocations" icon="layers">Allocations</L><L to="/manage/calendar" icon="calendar">Holidays &amp; leave</L></>}</>}
        {admin && <><L to="/manage/organisation" icon="building">Organisation &amp; policy</L><L to="/manage/roles" icon="key">Roles &amp; access</L><L to="/manage/audit" icon="shield">Audit log</L></>}
      </nav>
      <div className="main">
        <div className="topbar">
          <button className="btn ghost icon-only menu-btn" aria-label="Open menu" onClick={() => setOpen(!open)}><Icon name="menu" /></button>
          <span className="grow" />
          <NavLink to="/notifications" className="bell" aria-label={`Notifications${n ? `, ${n} unread` : ''}`}><Icon name="bell" />{n > 0 && <b>{n}</b>}</NavLink>
          <div className="usermenu">
            <button aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu(!menu)}><Avatar name={me.email} /><span className="small" style={{textAlign: 'left'}}>
              <strong style={{display: 'block'}}>{me.name ?? me.email.split('@')[0]}</strong><span className="muted">{ROLE_LABEL[topRole]}</span></span></button>
            {menu && <div className="pop" role="menu"><div className="who"><strong>{me.name ?? me.email}</strong><div className="muted small">{me.email}</div>
              <div className="muted small">{me.roles.length ? me.roles.map((r) => ROLE_LABEL[r] ?? r).join(' · ') : 'Employee'}</div></div>
              <NavLink to="/profile" role="menuitem"><Icon name="key" />Profile &amp; password</NavLink>
              <button role="menuitem" onClick={logout}><Icon name="logout" />Sign out</button></div>}
          </div>
        </div>
        <main id="main" tabIndex={-1} className="content"><Outlet /></main>
      </div>
    </div>);
}

function Need({ok, children}: {ok: boolean; children: React.ReactNode}) {
  return ok ? <>{children}</> : <div className="empty"><div className="empty-ico"><Icon name="lock" size={26} /></div><strong>You do not have access to this page</strong></div>;   // server enforces; UX only
}

export function App() {
  const {has} = useAuth();
  const admin = has('admin'), mgr = has('manager') || admin, fin = has('finance'), pm = has('project_manager');
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/forgot" element={<Forgot />} />
      <Route path="/set-password" element={<SetPassword />} />
      <Route element={<Shell />}>
        <Route path="/" element={<Navigate to="/dashboard" replace />} />
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/me/timesheet" element={<TimesheetPage />} />
        <Route path="/me/history" element={<HistoryPage />} />
        <Route path="/ask" element={<AskPage />} />
        <Route path="/notifications" element={<NotificationsPage />} />
        <Route path="/profile" element={<Profile />} />
        <Route path="/manager/approvals" element={<Need ok={mgr}><ApprovalsPage /></Need>} />
        <Route path="/manager/team" element={<Need ok={mgr}><TeamPage /></Need>} />
        <Route path="/manager/delegations" element={<Need ok={mgr}><DelegationsPage /></Need>} />
        <Route path="/project/effort" element={<ProjectEffortPage />} />
        <Route path="/reports" element={<Need ok={mgr || fin || pm}><ReportsPage /></Need>} />
        <Route path="/manage/employees" element={<Need ok={mgr || pm}><EmployeesPage /></Need>} />
        <Route path="/manage/projects" element={<Need ok={mgr || pm}><ProjectsPage /></Need>} />
        <Route path="/manage/allocations" element={<Need ok={mgr}><AllocationsPage /></Need>} />
        <Route path="/manage/calendar" element={<Need ok={mgr}><CalendarPage /></Need>} />
        <Route path="/manage/organisation" element={<Need ok={admin}><OrganisationPage /></Need>} />
        <Route path="/manage/roles" element={<Need ok={admin}><RolesPage /></Need>} />
        <Route path="/manage/audit" element={<Need ok={admin}><AuditPage /></Need>} />
        <Route path="*" element={<div className="empty"><strong>Page not found</strong></div>} />
      </Route>
    </Routes>);
}
