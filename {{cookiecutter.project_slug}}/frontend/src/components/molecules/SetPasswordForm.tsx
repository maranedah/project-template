// Redeems a one-time link (password reset or invitation): new password twice.

import { useState } from "react";
import type { FormEvent } from "react";
import { setPassword } from "../../api/auth";
import { Button } from "../atoms/Button";
import { TextInput } from "../atoms/TextInput";

const MIN_LENGTH = 10;

export function SetPasswordForm({ token, onDone }: { token: string; onDone: () => void }) {
  const [password, setValue] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (password.length < MIN_LENGTH) return setError(`La contraseña debe tener al menos ${MIN_LENGTH} caracteres.`);
    if (password !== repeat) return setError("Las contraseñas no coinciden.");
    setBusy(true);
    setError(null);
    try {
      await setPassword(token, password);
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="login-form" data-testid="set-password-form">
      <label htmlFor="new-password">Nueva contraseña</label>
      <TextInput
        id="new-password"
        type="password"
        autoComplete="new-password"
        data-testid="new-password"
        value={password}
        onChange={(e) => setValue(e.target.value)}
        disabled={busy}
        required
      />
      <label htmlFor="repeat-password">Repita la contraseña</label>
      <TextInput
        id="repeat-password"
        type="password"
        autoComplete="new-password"
        data-testid="repeat-password"
        value={repeat}
        onChange={(e) => setRepeat(e.target.value)}
        disabled={busy}
        required
      />
      {error && (
        <p className="error" role="alert" data-testid="set-password-error">
          {error}
        </p>
      )}
      <Button type="submit" data-testid="set-password-submit" disabled={busy}>
        Guardar contraseña
      </Button>
    </form>
  );
}
