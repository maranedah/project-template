// "Ingresar con ClaveÚnica": a plain link to the backend, which starts the OIDC flow.
// Rendered only when the backend reports ClaveÚnica as enabled (its client id is set).
// BEFORE CERTIFICATION replace this text button with the official one (HTML/CSS unmodified,
// https://wikiguias.digital.gob.cl/Manuales/BotónCU): the brand is registered.

import { useAuth } from "../../lib/AuthContext";

export function ClaveUnicaButton() {
  const { providers } = useAuth();
  if (!providers.claveunica) return null;
  return (
    <a className="btn" href="/api/auth/claveunica/start" data-testid="login-claveunica">
      Ingresar con ClaveÚnica
    </a>
  );
}
