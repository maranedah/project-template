// "Ingresar con Google": a plain link to the backend, which starts the OIDC flow.
// Rendered only when the backend reports Google as enabled (its client id is set).

import { useAuth } from "../../lib/AuthContext";

export function GoogleButton() {
  const { providers } = useAuth();
  if (!providers.google) return null;
  return (
    <a className="btn" href="/api/auth/google/start" data-testid="login-google">
      Ingresar con Google
    </a>
  );
}
