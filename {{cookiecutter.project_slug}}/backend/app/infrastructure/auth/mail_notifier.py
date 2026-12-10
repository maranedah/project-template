"""Set-password links by mail (only generated when a mail layer exists).

The link is minted when the message is enqueued; the outbox entry is `sensitive`, so its body
is replaced by a placeholder once the mail is sent and no secret stays in the database.
"""

from __future__ import annotations

from app.application.mail import MailService
from app.domain.auth import UserRepository
from app.domain.errors import NotFoundError
from app.domain.identity import SetPasswordPurpose
from app.domain.mail import MailMessage
from app.infrastructure.auth.notifier import Attachable

_TEXT = {
    SetPasswordPurpose.RESET: (
        "Restablecer su contraseña",
        (
            "Recibimos una solicitud para restablecer su contraseña en {app}.\n\n"
            "Defina una nueva con este enlace (sirve una sola vez y vence en {valid}):\n{link}\n\n"
            "Si usted no la pidió, ignore este mensaje: su contraseña actual no cambia."
        ),
    ),
    SetPasswordPurpose.INVITE: (
        "Invitación a {app}",
        (
            "Se creó una cuenta para usted en {app}.\n\n"
            "Defina su contraseña con este enlace (sirve una sola vez y vence en {valid}):\n{link}"
        ),
    ),
}
_VALID = {SetPasswordPurpose.RESET: "60 minutos", SetPasswordPurpose.INVITE: "72 horas"}


class MailPasswordResetNotifier(Attachable):
    def __init__(self, users: UserRepository, mail: MailService, *, app_name: str) -> None:
        self._users = users
        self._mail = mail
        self._app = app_name

    def send(self, user_id: int, purpose: SetPasswordPurpose) -> str | None:
        user = self._users.get(user_id)
        if user is None:
            raise NotFoundError("usuario no encontrado")
        link = self._issue(user_id, purpose)
        subject, body = _TEXT[purpose]
        message = MailMessage(
            to=(user.email,),
            subject=subject.format(app=self._app),
            text=body.format(app=self._app, valid=_VALID[purpose], link=link),
        )
        self._mail.enqueue(message, sensitive=True)
        return None
