import {createContext, useContext, type ReactNode} from 'react';
import {useQuery, useQueryClient} from '@tanstack/react-query';
import {ApiError, get, post} from './api/client';
import type {Me} from './api/types';

type Auth = {me: Me | null; loading: boolean; login: (email: string, password: string) => Promise<void>; logout: () => Promise<void>;
  has: (role: string) => boolean};
const Ctx = createContext<Auth>(null as never);
export const useAuth = () => useContext(Ctx);

export function AuthProvider({children}: {children: ReactNode}) {
  const qc = useQueryClient();
  const q = useQuery({queryKey: ['me'], retry: false, staleTime: 60_000,
    queryFn: async () => { try { return await get<Me>('/auth/me/'); } catch (e) { if (e instanceof ApiError && e.status === 401) return null; throw e; } }});
  const me = q.data ?? null;
  const value: Auth = {
    me, loading: q.isLoading,
    login: async (email, password) => { await post('/auth/login/', {email, password}); await qc.invalidateQueries({queryKey: ['me']}); },
    logout: async () => {
      try { await post('/auth/logout/'); } catch { /* session may already be gone; still leave */ }
      qc.clear();
      window.location.replace('/login');   // full reload: drops every in-memory cache and any stale shell state
    },
    has: (r) => !!me?.roles.includes(r),
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
