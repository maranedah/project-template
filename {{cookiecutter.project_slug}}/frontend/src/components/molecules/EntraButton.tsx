// "Ingresar con Microsoft": a plain link to the backend, which starts the OIDC flow.
// Rendered only when the backend reports Entra as enabled (its client id is set).

import { useAuth } from "../../lib/AuthContext";

export function EntraButton() {
  const { providers } = useAuth();
  if (!providers.entra) return null;
  return (
    <a className="btn" href="/api/auth/entra/start" data-testid="login-entra">
      Ingresar con Microsoft
    </a>
  );
}
