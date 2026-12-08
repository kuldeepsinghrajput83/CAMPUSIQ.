import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { authService } from "../services/authService";
import { tokens } from "../services/api";

const AuthContext = createContext(null);
export const HOME = { STUDENT: "/student", FACULTY: "/faculty", ADMIN: "/admin" };

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(!!tokens.access);

  useEffect(() => {
    if (!tokens.access) return;
    authService.me().then(setUser).catch(() => tokens.clear()).finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    const onLogout = () => setUser(null);
    window.addEventListener("auth:logout", onLogout);
    return () => window.removeEventListener("auth:logout", onLogout);
  }, []);

  const login = useCallback(async (username, password, role) => {
    await authService.login(username, password, role);
    const me = await authService.me();
    setUser(me);
    return me;
  }, []);

  const logout = useCallback(async () => {
    try { await authService.logout(); } catch { /* token already invalid: still log out locally */ }
    setUser(null);
  }, []);

  const value = useMemo(() => ({ user, loading, login, logout }), [user, loading, login, logout]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
