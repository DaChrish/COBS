import {
  createContext,
  useContext,
  useState,
  useCallback,
  useEffect,
  type ReactNode,
} from "react";
import { flushSync } from "react-dom";
import { ApiError, apiFetch } from "../api/client";

interface AuthUser {
  id: string;
  username: string;
  is_admin: boolean;
  /** A guest (name only) of one casual tournament; has no account page. */
  is_guest: boolean;
  guest_tournament_id: string | null;
}

interface AuthContextType {
  user: AuthUser | null;
  token: string | null;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
  setToken: (token: string) => Promise<void>;
  loading: boolean;
  /** /auth/me failed for a reason other than a rejected token; the token is kept. */
  connectionError: boolean;
  retry: () => void;
}

const AuthContext = createContext<AuthContextType | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [token, setTokenState] = useState<string | null>(
    () => localStorage.getItem("token")
  );
  const [loading, setLoading] = useState(true);
  const [connectionError, setConnectionError] = useState(false);

  const setToken = useCallback(async (t: string): Promise<void> => {
    localStorage.setItem("token", t);
    setTokenState(t);
    setLoading(true);
    setConnectionError(false);
    // Fetch user immediately so AuthGuard works on redirect
    try {
      const me = await apiFetch<AuthUser>("/auth/me");
      // Use flushSync to ensure React commits state before caller navigates
      flushSync(() => {
        setUser(me);
        setLoading(false);
      });
    } catch (e) {
      flushSync(() => {
        setConnectionError(!isRejectedToken(e));
        setLoading(false);
      });
    }
  }, []);

  const fetchMe = useCallback(async () => {
    setConnectionError(false);
    if (!token) {
      setLoading(false);
      return;
    }
    try {
      const me = await apiFetch<AuthUser>("/auth/me");
      setUser(me);
    } catch (e) {
      // On a protected route a rejected current token never gets here: apiFetch
      // navigates and does not settle. On a public route apiFetch has already
      // removed it. Otherwise the 401 is for a token replaced meanwhile; only
      // drop it if it is still the stored one, never a newer login.
      if (isRejectedToken(e)) {
        const stored = localStorage.getItem("token");
        if (stored === token || stored === null) {
          localStorage.removeItem("token");
          setTokenState(null);
        }
      } else {
        // Network error or 5xx: keep the session, let the user retry.
        setConnectionError(true);
      }
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    fetchMe();
  }, [fetchMe]);

  const retry = useCallback(() => {
    setLoading(true);
    fetchMe();
  }, [fetchMe]);

  const login = useCallback(async (username: string, password: string) => {
    const res = await apiFetch<{ access_token: string }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    localStorage.removeItem("admin_token");
    localStorage.setItem("token", res.access_token);
    setTokenState(res.access_token);
    // Fetch user immediately so AuthGuard sees user on redirect
    const me = await apiFetch<AuthUser>("/auth/me");
    setUser(me);
    setLoading(false);
  }, []);

  const logout = useCallback(() => {
    localStorage.removeItem("token");
    localStorage.removeItem("admin_token");
    setTokenState(null);
    setUser(null);
  }, []);

  return (
    <AuthContext.Provider value={{ user, token, login, logout, setToken, loading, connectionError, retry }}>
      {children}
    </AuthContext.Provider>
  );
}

function isRejectedToken(e: unknown) {
  return e instanceof ApiError && e.status === 401;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
