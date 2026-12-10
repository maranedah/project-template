// Route guard: children only for a signed-in user, otherwise the `fallback` (the login page).

import type { ReactNode } from "react";
import { useAuth } from "../../lib/AuthContext";

interface Props {
  fallback: ReactNode;
  children: ReactNode;
}

export function RequireAuth({ fallback, children }: Props) {
  const { status } = useAuth();
  if (status === "loading") return <p data-testid="auth-loading">Cargando…</p>;
  if (status === "anonymous") return <>{fallback}</>;
  return <>{children}</>;
}
