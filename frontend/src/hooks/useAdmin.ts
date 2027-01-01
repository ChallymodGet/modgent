import { useCallback, useEffect, useState } from 'react';
import { apiRequest, errorMessage } from '../utils/api';
import type { AdminHealth, AdminStats, AdminUser } from '../types';

/** Whether the signed-in user may see the Admin tab. False until the server says otherwise. */
export function useIsAdmin(): boolean {
  const [admin, setAdmin] = useState(false);
  useEffect(() => {
    apiRequest<{ admin: boolean }>('GET', '/admin/me')
      .then((body) => setAdmin(body.admin))
      .catch(() => setAdmin(false));
  }, []);
  return admin;
}

export interface AdminData {
  stats: AdminStats | null;
  users: AdminUser[];
  usersProblem: string;
  health: AdminHealth | null;
  error: string | null;
  loading: boolean;
  refresh: () => void;
}

/** The panel's three reads, loaded together and again whenever `days` changes. */
export function useAdminData(days: number): AdminData {
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [usersProblem, setUsersProblem] = useState('');
  const [health, setHealth] = useState<AdminHealth | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(() => {
    setLoading(true);
    setError(null);
    Promise.all([
      apiRequest<AdminStats>('GET', '/admin/stats', { params: { days: String(days) } }),
      apiRequest<{ users: AdminUser[]; problem: string }>('GET', '/admin/users'),
      apiRequest<AdminHealth>('GET', '/admin/health'),
    ])
      .then(([nextStats, nextUsers, nextHealth]) => {
        setStats(nextStats);
        setUsers(nextUsers.users);
        setUsersProblem(nextUsers.problem);
        setHealth(nextHealth);
      })
      .catch((err) => setError(errorMessage(err, 'Could not load the admin panel.')))
      .finally(() => setLoading(false));
  }, [days]);

  useEffect(refresh, [refresh]);

  return { stats, users, usersProblem, health, error, loading, refresh };
}
