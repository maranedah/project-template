"""FirmaGob simulator speaking the API v2 contract (local development and demos).

Same contract as the Gobierno Digital service
(https://wikiguias.digital.gob.cl/Manuales/integracion-api-firma), so local runs and the real
service share the backend code:

- `POST /firma/v2/files/tickets` (and `/files/tickets`) with JSON `{api_token_key, token,
  files[]}`; `token` is an HS256 JWT signed with `FAKE_FIRMAGOB_SECRET`, claims `entity`,
  `run`, `expiration` (Chile local time), `purpose`.
- Purpose `Desatendido`: no OTP. Any other purpose (e.g. `Propósito General`) is an attended
  signature: it needs the `OTP` header with the fixed test code `FAKE_FIRMAGOB_OTP` (default
  `123456`). Five wrong OTPs in a row for one RUN answer 429 until a correct one arrives, as
  the real service does.
- Response: `files[]` (the "signed" PDF in base64, `status` OK, `checksum_original`),
  `metadata` and `idSolicitud`. Errors use the published messages (400/404/412/429).

It does NOT sign cryptographically: it appends a comment saying who "signed" and that the
signature is simulated, with no legal validity.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
from datetime import UTC, datetime
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse

app = FastAPI(title="fake-firmagob", version="2.0.0")

SECRET = os.environ.get("FAKE_FIRMAGOB_SECRET", "fake-firmagob-secret")
TEST_OTP = os.environ.get("FAKE_FIRMAGOB_OTP", "123456")
UNATTENDED_PURPOSE = "Desatendido"
_MAX = 5 * 1024 * 1024
_TYPES = {"application/pdf", "application/xml", "application/json"}
_failed: dict[str, int] = {}
_sequence = [570880299954240000]
_CHILE = ZoneInfo("America/Santiago")


def _error(status: int, message: str) -> JSONResponse:
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    return JSONResponse({"timestamp": stamp, "status": status, "error": message}, status)


def _b64url(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _claims(token: str) -> dict[str, Any] | JSONResponse:
    try:
        header, body, signature = token.split(".")
        expected = hmac.new(SECRET.encode(), f"{header}.{body}".encode(), hashlib.sha256)
        if not hmac.compare_digest(_b64url(signature), expected.digest()):
            return _error(400, "El token no está correctamente firmado")
        claims = json.loads(_b64url(body))
    except (ValueError, binascii.Error):
        return _error(400, "Error al decodificar el token favor revisar el formato.")
    if not isinstance(claims, dict):
        return _error(400, "Error al decodificar el token favor revisar el formato.")
    if not all(claims.get(k) for k in ("entity", "run", "expiration", "purpose")):
        return _error(400, "Favor revisar los campos del token, ya que contiene datos vacíos")
    try:
        expires = datetime.strptime(str(claims["expiration"]), "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return _error(
            400,
            "Formato de campo expiration en token, está mal emitido, el formato de ejemplo es "
            "el siguiente : 2020-01-29T13:28:00",
        )
    if expires.replace(tzinfo=_CHILE) < datetime.now(UTC):
        return _error(400, "Fecha de expiración del token está vencida")
    return claims


def _sign(content: bytes, run: str, purpose: str, request_id: int) -> bytes:
    mark = (
        f"\n% FIRMA SIMULADA (fake-firmagob): sin validez legal. run={run} "
        f"proposito={purpose} solicitud={request_id} "
        f"sello={datetime.now(UTC).isoformat()}\n"
    )
    return content + mark.encode()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "fake-firmagob", "api": "v2"}


@app.post("/firma/v2/files/tickets", response_model=None)
@app.post("/files/tickets", response_model=None)
def tickets(
    body: dict[str, Any],
    otp: Annotated[str | None, Header(alias="OTP")] = None,
) -> dict[str, Any] | JSONResponse:
    if len(json.dumps(body)) > _MAX:
        return _error(400, "Solicitud excede el tamaño máximo que son 5 MB.")
    if not str(body.get("api_token_key") or ""):
        return _error(400, "Aplicación no existe en la RA")
    claims = _claims(str(body.get("token") or ""))
    if isinstance(claims, JSONResponse):
        return claims
    run = str(claims["run"])
    if not re.fullmatch(r"\d{1,9}", run):
        return _error(404, "Certificado no encontrado")
    purpose = str(claims["purpose"])
    if purpose != UNATTENDED_PURPOSE:
        if _failed.get(run, 0) >= 5 and otp != TEST_OTP:
            return _error(429, "Ha excedido el número máximo de intentos de OTP. Intente mas tarde")
        if otp != TEST_OTP:
            _failed[run] = _failed.get(run, 0) + 1
            return _error(
                412,
                "El OTP ingresado no es válido. Favor validar la configuración de su "
                "dispositivo e intentar nuevamente",
            )
        _failed.pop(run, None)
    files = body.get("files")
    if not isinstance(files, list) or not files:
        return _error(400, "Debe Adjuntar Documento/s, a Firmar")
    _sequence[0] += 1
    request_id = _sequence[0]
    out = []
    for item in files:
        if not isinstance(item, dict) or item.get("content-type") not in _TYPES:
            return _error(400, "Tipo de documento no permitido")
        try:
            content = base64.b64decode(str(item.get("content") or ""), validate=True)
        except (ValueError, binascii.Error):
            return _error(400, "Cuerpo de la solicitud mal formada")
        signed = (
            _sign(content, run, purpose, request_id)
            if item["content-type"] == "application/pdf"
            else content
        )
        out.append(
            {
                "content": base64.b64encode(signed).decode("ascii"),
                "status": "OK",
                "contentType": item["content-type"],
                "description": item.get("description"),
                "documentStatus": "FIRMADO",
                "checksum_original": item.get("checksum") or "",
            }
        )
    return {
        "files": out,
        "metadata": {
            "otpExpired": False,
            "filesSigned": len(out),
            "signedFailed": 0,
            "objectsReceived": len(out),
        },
        "idSolicitud": request_id,
    }
