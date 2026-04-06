import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import { api } from '../utils/api';
import AsyncStorage from '@react-native-async-storage/async-storage';

type User = {
  user_id: string;
  email: string;
  name: string;
  role: string;
  gym_id: string | null;
  must_reset_password: boolean;
  [key: string]: any;
};

const USER_SNAPSHOT_KEY = 'user_snapshot';

type AuthCtx = {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<User>;
  register: (email: string, password: string, name: string, phone: string, role: string) => Promise<User>;
  googleAuth: (idToken: string) => Promise<User>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
};

const AuthContext = createContext<AuthCtx>(null as any);
export const useAuth = () => useContext(AuthContext);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const persistUser = useCallback(async (nextUser: User | null) => {
    setUser(nextUser);
    if (nextUser) {
      await AsyncStorage.setItem(USER_SNAPSHOT_KEY, JSON.stringify(nextUser));
    } else {
      await AsyncStorage.removeItem(USER_SNAPSHOT_KEY);
    }
  }, []);

  const checkAuth = useCallback(async () => {
    try {
      const [token, snapshot] = await Promise.all([
        AsyncStorage.getItem('access_token'),
        AsyncStorage.getItem(USER_SNAPSHOT_KEY),
      ]);

      if (!token) {
        await persistUser(null);
        return;
      }

      await api.setToken(token);

      if (snapshot) {
        try {
          const cachedUser = JSON.parse(snapshot);
          if (cachedUser?.user_id && cachedUser?.role) {
            setUser(cachedUser);
            setLoading(false);
          }
        } catch {}
      }

      if (token) {
        const u = await api.get('/api/auth/me');
        await persistUser(u);
      }
    } catch {
      await api.clearToken();
      await persistUser(null);
    } finally {
      setLoading(false);
    }
  }, [persistUser]);

  useEffect(() => { checkAuth(); }, [checkAuth]);

  const login = async (email: string, password: string) => {
    const res = await api.post('/api/auth/login', { email, password });
    await api.setToken(res.access_token);
    await AsyncStorage.setItem('refresh_token', res.refresh_token);
    await persistUser(res.user);
    return res.user;
  };

  const register = async (email: string, password: string, name: string, phone: string, role: string) => {
    const res = await api.post('/api/auth/register', { email, password, name, phone, role });
    await api.setToken(res.access_token);
    await AsyncStorage.setItem('refresh_token', res.refresh_token);
    await persistUser(res.user);
    return res.user;
  };

  const googleAuth = async (idToken: string) => {
    const res = await api.post('/api/auth/google-session', { id_token: idToken });
    await api.setToken(res.access_token);
    await AsyncStorage.setItem('refresh_token', res.refresh_token);
    await persistUser(res.user);
    return res.user;
  };

  const logout = async () => {
    try { await api.post('/api/auth/logout'); } catch {}
    await api.clearToken();
    await persistUser(null);
  };

  const refreshUser = useCallback(async () => {
    try {
      const u = await api.get('/api/auth/me');
      await persistUser(u);
    } catch {}
  }, [persistUser]);

  return (
    <AuthContext.Provider value={{ user, loading, login, register, googleAuth, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
}
