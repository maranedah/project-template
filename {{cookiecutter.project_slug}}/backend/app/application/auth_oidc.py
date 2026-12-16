"""OIDC sign-in (authorization-code flow) for external providers.

`start` returns the provider URL plus the `state` and `nonce` the caller must remember (the
HTTP layer binds them to the browser in a signed cookie). `finish` verifies the identity and
matches an EXISTING account: by e-mail for Entra and Google, by RUN for ClaveÚnica. Accounts are never
created here and every attempt, rejections included, is logged as a sign-in event.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass

from app.application.auth import AuthService, SignedIn
from app.domain.auth import IdentityRejectedError, OidcIdentity, OidcProvider, UserRepository
from app.domain.errors import AuthenticationError, NotFoundError
from app.domain.identity import AuthMethod, SignInOutcome, User, UserStatus


@dataclass(frozen=True)
class OidcStart:
    url: str
    state: str
    nonce: str


class OidcSignIn:
    def __init__(self, auth: AuthService, users: UserRepository, providers: dict[str, OidcProvider]) -> None:
        self._auth = auth
        self._users = users
        self._providers = providers

    def provider(self, name: str) -> OidcProvider:
        found = self._providers.get(name)
        if found is None:
            raise NotFoundError("proveedor de ingreso no disponible")
        return found

    def enabled(self) -> list[str]:
        return sorted(self._providers)

    def logout_url(self, name: str, redirect: str) -> str | None:
        provider = self._providers.get(name)
        return provider.logout_url(redirect) if provider else None

    def start(self, name: str, redirect_uri: str) -> OidcStart:
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        url = self.provider(name).authorization_url(redirect_uri=redirect_uri, state=state, nonce=nonce)
        return OidcStart(url, state, nonce)

    def finish(
        self, name: str, *, code: str, state: str, nonce: str, redirect_uri: str,
        ip: str | None = None, user_agent: str | None = None,
    ) -> SignedIn:  # fmt: skip
        provider = self.provider(name)
        method = AuthMethod(provider.method)
        try:
            identity = provider.identify(code=code, redirect_uri=redirect_uri, state=state, nonce=nonce)
        except IdentityRejectedError as exc:
            self._auth.record(
                SignInOutcome.IDENTITY_REJECTED, method, email="", ip=ip, user_agent=user_agent, detail=str(exc)[:300]
            )
            raise
        user = self._match(identity)
        label = identity.email or f"RUN {identity.run}"
        if user is None:
            self._auth.record(
                SignInOutcome.UNKNOWN_USER, method, email=label, ip=ip, user_agent=user_agent, detail="no_account"
            )
            raise AuthenticationError(
                "No hay una cuenta habilitada para su identidad. Solicítela al administrador.",
                code="account_not_registered",
            )
        if user.auth_method is not method:
            self._auth.record(SignInOutcome.WRONG_METHOD, method, email=label, user=user, ip=ip, user_agent=user_agent)
            raise AuthenticationError(
                "Su cuenta no está habilitada para ingresar con este método.", code="wrong_method"
            )
        if user.status is UserStatus.DISABLED:
            self._auth.record(SignInOutcome.DISABLED, method, email=label, user=user, ip=ip, user_agent=user_agent)
            raise AuthenticationError("Su cuenta está deshabilitada. Contacte al administrador.", code="account_disabled")
        return self._auth.open_session_for(user, method, ip, user_agent)

    def _match(self, identity: OidcIdentity) -> User | None:
        if identity.run:  # ClaveÚnica: the RUN is the key, never `sub`
            return self._users.get_by_run(identity.run)
        if identity.email:
            return self._users.get_by_email(identity.email)
        return None
