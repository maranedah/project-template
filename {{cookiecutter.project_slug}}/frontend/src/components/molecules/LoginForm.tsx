// E-mail + password form. Shows the backend's message (wrong credentials, locked account).

import { useState } from "react";
import type { FormEvent } from "react";
import { useAuth } from "../../lib/AuthContext";
import { Button } from "../atoms/Button";
import { TextInput } from "../atoms/TextInput";

export function LoginForm({ onForgot }: { onForgot: () => void }) {
  const { signIn } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await signIn(email.trim(), password);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="login-form" data-testid="login-form">
      <label htmlFor="login-email">Correo electrónico</label>
      <TextInput
        id="login-email"
        type="email"
        autoComplete="username"
        data-testid="login-email"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
        disabled={busy}
        required
      />
      <label htmlFor="login-password">Contraseña</label>
      <TextInput
        id="login-password"
        type="password"
        autoComplete="current-password"
        data-testid="login-password"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        disabled={busy}
        required
      />
      {error && (
        <p className="error" role="alert" data-testid="login-error">
          {error}
        </p>
      )}
      <Button type="submit" data-testid="login-submit" disabled={busy}>
        {busy ? "Ingresando…" : "Ingresar"}
      </Button>
      <button type="button" className="link" data-testid="login-forgot" onClick={onForgot}>
        ¿Olvidó su contraseña?
      </button>
    </form>
  );
}
