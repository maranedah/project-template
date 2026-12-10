// Asks for a set-password link. The answer is the same whether or not the address has an account.

import { useState } from "react";
import type { FormEvent } from "react";
import { requestPasswordReset } from "../../api/auth";
import { Button } from "../atoms/Button";
import { TextInput } from "../atoms/TextInput";

export function ForgotPasswordForm({ onBack }: { onBack: () => void }) {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await requestPasswordReset(email.trim());
      setSent(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  if (sent) {
    return (
      <div data-testid="forgot-sent">
        <p>Si el correo tiene una cuenta, recibirá un enlace para definir una nueva contraseña.</p>
        <button type="button" className="link" onClick={onBack}>
          Volver a ingresar
        </button>
      </div>
    );
  }
  return (
    <form onSubmit={submit} className="login-form" data-testid="forgot-form">
      <label htmlFor="forgot-email">Correo electrónico</label>
      <TextInput
        id="forgot-email"
        type="email"
        data-testid="forgot-email"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
        disabled={busy}
        required
      />
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <Button type="submit" data-testid="forgot-submit" disabled={busy}>
        Enviar enlace
      </Button>
      <button type="button" className="link" onClick={onBack}>
        Volver a ingresar
      </button>
    </form>
  );
}
