// Auth context: who is signed in, which sign-in methods exist, sign in / out, `can(permission)`.
// The backend decides everything; `can` only hides what the server would refuse anyway.

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { fetchMe, fetchProviders, login, logout } from "../api/auth";
import type { Me, Providers } from "../api/authTypes";

type Status = "loading" | "anonymous" | "authenticated";

interface AuthState {
  status: Status;
  me: Me | null;
  providers: Providers;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  can: (permission: string) => boolean;
}

const NO_PROVIDERS: Providers = { password: true, entra: false, google: false, claveunica: false };
const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>("loading");
  const [me, setMe] = useState<Me | null>(null);
  const [providers, setProviders] = useState<Providers>(NO_PROVIDERS);

  useEffect(() => {
    let cancelled = false;
    Promise.all([fetchMe(), fetchProviders().catch(() => NO_PROVIDERS)])
      .then(([user, available]) => {
        if (cancelled) return;
        setMe(user);
        setProviders(available);
        setStatus(user ? "authenticated" : "anonymous");
      })
      .catch(() => {
        if (!cancelled) setStatus("anonymous");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const signIn = useCallback(async (email: string, password: string) => {
    const user = await login(email, password);
    setMe(user);
    setStatus("authenticated");
  }, []);

  const signOut = useCallback(async () => {
    const result = await logout();
    setMe(null);
    setStatus("anonymous");
    // ClaveÚnica keeps its own session for 60 s: its logout is mandatory.
    if (result.logout_url) window.location.assign(result.logout_url);
  }, []);

  const value = useMemo<AuthState>(
    () => ({
      status,
      me,
      providers,
      signIn,
      signOut,
      can: (permission) => me?.permissions.includes(permission) ?? false,
    }),
    [status, me, providers, signIn, signOut],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const value = useContext(Ctx);
  if (!value) throw new Error("useAuth must be used inside <AuthProvider>");
  return value;
}
