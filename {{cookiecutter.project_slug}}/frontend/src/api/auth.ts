// Auth endpoints. The session lives in an HttpOnly cookie the browser sends by itself;
// nothing here ever reads or stores a token. Errors surface the backend's Spanish message.

import type { LogoutResult, Me, Providers } from "./authTypes";

export class AuthError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    let message = "No se pudo completar la operación.";
    let code = "error";
    try {
      const body = (await res.json()) as { detail?: { code?: string; message?: string } | string };
      if (typeof body.detail === "string") message = body.detail;
      else if (body.detail) {
        message = body.detail.message ?? message;
        code = body.detail.code ?? code;
      }
    } catch {
      // non-JSON body: keep the generic message
    }
    throw new AuthError(message, code, res.status);
  }
  return (await res.json()) as T;
}

/** The signed-in user, or null when there is no valid session. */
export async function fetchMe(): Promise<Me | null> {
  try {
    return await call<Me>("/api/auth/me");
  } catch (e) {
    if (e instanceof AuthError && e.status === 401) return null;
    throw e;
  }
}

export function fetchProviders(): Promise<Providers> {
  return call<Providers>("/api/auth/providers");
}

export function login(email: string, password: string): Promise<Me> {
  return call<Me>("/api/auth/login", { method: "POST", body: JSON.stringify({ email, password }) });
}

export function logout(): Promise<LogoutResult> {
  return call<LogoutResult>("/api/auth/logout", { method: "POST" });
}

export async function requestPasswordReset(email: string): Promise<void> {
  await call("/api/auth/password-reset/request", { method: "POST", body: JSON.stringify({ email }) });
}

/** Redeems the one-time link of a reset or an invitation. */
export async function setPassword(token: string, password: string): Promise<void> {
  await call("/api/auth/set-password", { method: "POST", body: JSON.stringify({ token, password }) });
}
