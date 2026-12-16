// Page: sign-in. `providers` is a slot for the external sign-in buttons (Microsoft, Google, ClaveÚnica):
// the App (generated with the chosen options) passes only the ones this project has.
// Also handles ?reset_token=... (set-password link) and ?auth_error=... (failed external sign-in).

import { useState } from "react";
import type { ReactNode } from "react";
import { PROJECT_NAME } from "../../project";
import { ForgotPasswordForm } from "../molecules/ForgotPasswordForm";
import { LoginForm } from "../molecules/LoginForm";
import { SetPasswordForm } from "../molecules/SetPasswordForm";
import "./LoginPage.css";

const AUTH_ERRORS: Record<string, string> = {
  account_not_registered: "No hay una cuenta habilitada para su identidad. Solicítela al administrador.",
  wrong_method: "Su cuenta no está habilitada para ingresar con este método.",
  account_disabled: "Su cuenta está deshabilitada. Contacte al administrador.",
  oidc_cancelled: "Se canceló el ingreso.",
  oidc_state: "La solicitud de inicio de sesión expiró. Intente nuevamente.",
  oidc_token_invalid: "No se pudo validar su identidad. Intente nuevamente.",
  oidc_unavailable: "El proveedor de identidad no responde. Intente nuevamente.",
  oidc_failed: "No se pudo ingresar. Intente nuevamente.",
};

function readUrlState() {
  const params = new URLSearchParams(window.location.search);
  const token = params.get("reset_token");
  const error = params.get("auth_error");
  if (token || error) window.history.replaceState(null, "", window.location.pathname);
  return { token, error: error ? (AUTH_ERRORS[error] ?? AUTH_ERRORS.oidc_failed) : null };
}

export function LoginPage({ providers }: { providers?: ReactNode }) {
  const [initial] = useState(readUrlState);
  const [view, setView] = useState<"login" | "forgot" | "set" | "done">(initial.token ? "set" : "login");

  return (
    <main className="login" data-testid="login-page">
      <h1>{PROJECT_NAME}</h1>
      {initial.error && view === "login" && (
        <p className="error" role="alert" data-testid="login-error">
          {initial.error}
        </p>
      )}
      {view === "done" && (
        <p className="notice" role="status" data-testid="password-saved">
          Contraseña guardada. Ya puede ingresar.
        </p>
      )}
      {(view === "login" || view === "done") && (
        <>
          <LoginForm onForgot={() => setView("forgot")} />
          {providers && <div className="providers">{providers}</div>}
        </>
      )}
      {view === "forgot" && <ForgotPasswordForm onBack={() => setView("login")} />}
      {view === "set" && initial.token && (
        <SetPasswordForm token={initial.token} onDone={() => setView("done")} />
      )}
    </main>
  );
}
