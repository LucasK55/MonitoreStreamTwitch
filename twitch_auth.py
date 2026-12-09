"""Inicio de sesión con Twitch usando Device Code Flow (cliente público, sin Client Secret).

Flujo:
  1. start_device_flow() pide un código a Twitch.
  2. El usuario entra a twitch.tv/activate y escribe el código.
  3. poll_device_token() consulta hasta que el usuario aprueba y guarda los tokens.
  4. access_token() devuelve un token válido y lo renueva solo cuando está por vencer.

Los tokens se guardan en %APPDATA%\\MonitoreStreamTwitch\\twitch_auth.json, separado de
config.json, para que la ventana y el bot no se pisen al guardar.
Docs: https://dev.twitch.tv/docs/authentication/getting-tokens-oauth/#device-code-grant-flow
"""

import json
import logging
import os
import threading
import time

import requests

from config_store import config_dir

log = logging.getLogger("bot")

# Client ID de la app pública "Stream Monitor" registrada en https://dev.twitch.tv/console/apps
# (tipo de cliente: Público). No es secreto: puede ir en el código.
TWITCH_PUBLIC_CLIENT_ID = "ww9akdc6hr1f4w8c6fj41efkkys8du"

DEVICE_URL = "https://id.twitch.tv/oauth2/device"
TOKEN_URL = "https://id.twitch.tv/oauth2/token"
VALIDATE_URL = "https://id.twitch.tv/oauth2/validate"
REVOKE_URL = "https://id.twitch.tv/oauth2/revoke"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
HTTP_TIMEOUT = 15

# Ver si un canal está en vivo no necesita permisos. Twitch exige el parámetro "scopes",
# así que primero se prueba vacío y, si lo rechaza, se usa uno de solo lectura.
SCOPE_CANDIDATES = ("", "user:read:follows")


class AuthError(Exception):
    """La sesión de Twitch no es válida y hay que volver a conectar."""


class DeviceFlowPending(Exception):
    """El usuario todavía no aprobó el código."""


def auth_path():
    return config_dir() / "twitch_auth.json"


class TwitchAuth:
    def __init__(self, path=None):
        self.path = path or auth_path()
        self._lock = threading.RLock()
        self._data = {}
        self.session = requests.Session()
        self._load()

    # ---------- estado ----------

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and data.get("refresh_token"):
                self._data = data
        except (OSError, json.JSONDecodeError):
            self._data = {}

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2)
        os.replace(tmp, self.path)

    @property
    def connected(self):
        with self._lock:
            return bool(self._data.get("refresh_token"))

    @property
    def login(self):
        with self._lock:
            return self._data.get("login", "")

    @property
    def client_id(self):
        with self._lock:
            return self._data.get("client_id", "")

    def _store_tokens(self, client_id, tok, scope):
        self._data.update({
            "client_id": client_id,
            "scope": scope,
            "access_token": tok["access_token"],
            "refresh_token": tok["refresh_token"],
            "expires_at": time.time() + int(tok.get("expires_in", 14400)),
        })

    # ---------- Device Code Flow ----------

    def start_device_flow(self, client_id):
        """Pide un código. Devuelve user_code, verification_uri, device_code, interval, expires_in y scope."""
        if not client_id:
            raise AuthError("Falta el Client ID de la app de Twitch.")
        last = None
        for scope in SCOPE_CANDIDATES:
            resp = self.session.post(DEVICE_URL, data={"client_id": client_id, "scopes": scope},
                                     timeout=HTTP_TIMEOUT)
            data = _json(resp)
            if resp.status_code == 200 and data.get("device_code"):
                data["scope"] = scope
                data["client_id"] = client_id
                return data
            last = data.get("message") or resp.status_code
        raise AuthError(f"Twitch rechazó el pedido de código: {last}")

    def poll_device_token(self, flow):
        """Una consulta. Lanza DeviceFlowPending si el usuario aún no aprobó; AuthError si venció o se rechazó."""
        resp = self.session.post(TOKEN_URL, data={
            "client_id": flow["client_id"],
            "scopes": flow["scope"],
            "device_code": flow["device_code"],
            "grant_type": DEVICE_GRANT,
        }, timeout=HTTP_TIMEOUT)
        data = _json(resp)
        if resp.status_code == 200 and data.get("access_token"):
            with self._lock:
                self._data = {}
                self._store_tokens(flow["client_id"], data, flow["scope"])
                self._data["login"] = self._validate(data["access_token"]).get("login", "")
                self._save()
            return self.login
        message = str(data.get("message", "")).lower()
        if "authorization_pending" in message or "slow_down" in message:
            raise DeviceFlowPending()
        raise AuthError(f"No se pudo conectar: {data.get('message', resp.status_code)}")

    def _validate(self, token):
        resp = self.session.get(VALIDATE_URL, headers={"Authorization": f"OAuth {token}"}, timeout=HTTP_TIMEOUT)
        return _json(resp) if resp.status_code == 200 else {}

    # ---------- uso del token ----------

    def access_token(self, force_refresh=False):
        """Token válido para la API. Lo renueva si vence en menos de 5 minutos o si se fuerza."""
        with self._lock:
            if not self.connected:
                raise AuthError("No hay una cuenta de Twitch conectada.")
            if force_refresh or time.time() > self._data.get("expires_at", 0) - 300:
                self._refresh()
            return self._data["access_token"]

    def _refresh(self):
        resp = self.session.post(TOKEN_URL, data={
            "grant_type": "refresh_token",
            "refresh_token": self._data["refresh_token"],
            "client_id": self._data["client_id"],
        }, timeout=HTTP_TIMEOUT)
        data = _json(resp)
        if resp.status_code == 200 and data.get("access_token"):
            # El refresh token es de un solo uso: hay que guardar el nuevo enseguida.
            self._store_tokens(self._data["client_id"], data, self._data.get("scope", ""))
            self._save()
            log.info("Sesión de Twitch renovada.")
            return
        if resp.status_code in (400, 401):
            self._clear()
            raise AuthError("La sesión de Twitch venció. Volvé a conectar tu cuenta en Cuentas.")
        raise RuntimeError(f"No se pudo renovar la sesión de Twitch ({resp.status_code}).")

    def logout(self):
        with self._lock:
            token, client_id = self._data.get("access_token"), self._data.get("client_id")
            self._clear()
        if token and client_id:
            try:
                self.session.post(REVOKE_URL, data={"client_id": client_id, "token": token}, timeout=HTTP_TIMEOUT)
            except requests.RequestException:
                pass

    def _clear(self):
        self._data = {}
        try:
            os.remove(self.path)
        except OSError:
            pass


def _json(resp):
    try:
        data = resp.json()
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}
