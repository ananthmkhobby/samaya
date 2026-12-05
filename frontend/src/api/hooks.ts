import {useQuery} from '@tanstack/react-query';
import {get} from './client';
import type {Employee, OrgUnit, Page, ProjectFull} from './types';

export const useEmployees = () => useQuery({queryKey: ['employees'], queryFn: async () => {
  const out: Employee[] = []; let url: string | null = '/employees/?page_size=200';
  for (let i = 0; i < 10 && url; i++) { const p: Page<Employee> = await get(url); out.push(...p.results); url = p.next ? (() => { const u = new URL(p.next!); return u.pathname.replace('/api/v1', '') + u.search; })() : null; }
  return out; }});
export const useProjects = () => useQuery({queryKey: ['projects-full'], queryFn: async () => (await get<Page<ProjectFull>>('/projects/?page_size=100')).results});
export const useOrgUnits = () => useQuery({queryKey: ['org-units'], queryFn: () => get<OrgUnit[]>('/org-units/')});
