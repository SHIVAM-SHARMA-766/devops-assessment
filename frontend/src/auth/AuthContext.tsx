import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, ApiError, type User } from "../lib/api";

interface AuthState {
  user: User | null;
  ready: boolean;
  login: (email: string, password: string, examCode?: string) => Promise<User>;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
}

const Ctx = createContext<AuthState>(null as unknown as AuthState);
export const useAuth = () => useContext(Ctx);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    api.get<User>("/auth/me")
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setReady(true));
  }, []);

  const login = useCallback(async (email: string, password: string, exam_code?: string) => {
    const u = await api.post<User>("/auth/login",
      exam_code ? { email, password, exam_code } : { email, password });
    setUser(u);
    return u;
  }, []);

  const refresh = useCallback(async () => {
    try { setUser(await api.get<User>("/auth/me")); } catch { setUser(null); }
  }, []);

  const logout = useCallback(async () => {
    try { await api.post("/auth/logout"); }
    catch (e) { if (!(e instanceof ApiError)) throw e; }
    setUser(null);
  }, []);

  return <Ctx.Provider value={{ user, ready, login, refresh, logout }}>{children}</Ctx.Provider>;
}
