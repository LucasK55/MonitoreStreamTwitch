"""Lógica del bot: Discord + monitoreo de Twitch.

El bot corre en un hilo propio con su propio event loop, para que la
ventana (Tkinter) no se congele. Todo lo que bloquea (requests, pyautogui,
sonido) se ejecuta con asyncio.to_thread para no trabar el loop de Discord.
"""

import asyncio
import logging
import os
import re
import sys
import threading
import time
import webbrowser
from urllib.parse import urlparse

import discord
import requests

from twitch_auth import AuthError

log = logging.getLogger("bot")

TWITCH_TOKEN_URL = "https://id.twitch.tv/oauth2/token"
TWITCH_STREAMS_URL = "https://api.twitch.tv/helix/streams"
HTTP_TIMEOUT = 15
# Segundos que vale un aviso sin que la API de Twitch confirme que el canal sigue en vivo.
# La API suele enterarse unos minutos después que Discord.
ALERT_TTL = 15 * 60


def resource_path(name: str) -> str:
    """Ruta a un archivo incluido junto al programa (también dentro de un .exe de PyInstaller)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def is_twitch_url(url: str) -> bool:
    """True solo si el dominio es realmente twitch.tv (no 'evil.com/?twitch.tv')."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return parsed.scheme in ("http", "https") and (host == "twitch.tv" or host.endswith(".twitch.tv"))


def channel_from_url(url: str):
    """Canal (en minúsculas) de un link a un canal de Twitch; None si es un clip, un video, etc."""
    parsed = urlparse(url)
    if (parsed.hostname or "").lower() not in ("twitch.tv", "www.twitch.tv", "m.twitch.tv"):
        return None
    # En Discord el link puede venir pegado a signos: <link>, **link**, (link).
    match = re.fullmatch(r"/([A-Za-z0-9_]{1,25})/?[^\w/]*", parsed.path)
    return match.group(1).lower() if match else None


# ==========================
# TWITCH
# ==========================

class AppToken:
    """Token "de aplicación" (Client ID + Client Secret). Modo avanzado / compatibilidad."""

    def __init__(self, client_id: str, client_secret: str, session):
        self.client_id = client_id
        self.client_secret = client_secret
        self.session = session
        self._token = None
        self._expires_at = 0.0

    def access_token(self, force_refresh=False):
        if force_refresh or self._token is None or time.time() > self._expires_at:
            resp = self.session.post(
                TWITCH_TOKEN_URL,
                params={"client_id": self.client_id, "client_secret": self.client_secret,
                        "grant_type": "client_credentials"},
                timeout=HTTP_TIMEOUT,
            )
            data = resp.json()
            if resp.status_code != 200 or "access_token" not in data:
                raise RuntimeError(f"No se pudo obtener el token de Twitch: {data.get('message', resp.status_code)}")
            self._token = data["access_token"]
            # Se renueva un minuto antes de que venza.
            self._expires_at = time.time() + int(data.get("expires_in", 3600)) - 60
            log.info("Token de Twitch obtenido.")
        return self._token


class TwitchAPI:
    """Cliente mínimo de la API Helix. El token lo da un proveedor con access_token(force_refresh)."""

    def __init__(self, client_id: str, token_provider, session=None):
        self.client_id = client_id
        self.tokens = token_provider
        self.session = session or requests.Session()

    def get_live_streams(self, channels):
        """Devuelve {canal_en_minúsculas: datos_del_stream} para los canales en vivo."""
        live = {}
        # La API acepta hasta 100 user_login por consulta.
        for i in range(0, len(channels), 100):
            chunk = channels[i:i + 100]
            for attempt in range(2):
                token = self.tokens.access_token(force_refresh=attempt > 0)
                resp = self.session.get(
                    TWITCH_STREAMS_URL,
                    headers={"Client-ID": self.client_id, "Authorization": f"Bearer {token}"},
                    params=[("user_login", c) for c in chunk],
                    timeout=HTTP_TIMEOUT,
                )
                if resp.status_code == 401 and attempt == 0:
                    # Token vencido o revocado: se renueva y se reintenta una vez.
                    continue
                resp.raise_for_status()
                for stream in resp.json().get("data", []):
                    live[stream["user_login"].lower()] = stream
                break
        return live


# ==========================
# ACCIONES EN PANTALLA
# ==========================

def play_sound():
    try:
        import winsound
    except ImportError:
        return  # Solo disponible en Windows.
    path = resource_path("sound.wav")
    if os.path.exists(path):
        winsound.PlaySound(path, winsound.SND_FILENAME)


def open_stream_and_send_message(url, cfg, paste_text=None):
    """Abre el stream y escribe el mensaje en el chat. Es bloqueante: llamar con to_thread."""
    import pyautogui  # Import diferido: necesita una pantalla disponible.

    log.info(f"Abriendo stream: {url}")
    webbrowser.open(url)
    if cfg.get("play_sound", True):
        play_sound()
    time.sleep(2.5)  # Espera a que cargue el navegador.

    coords = cfg.get("chat_click_coords")
    if not coords:
        log.warning("No hay coordenadas del chat configuradas; no se envía el mensaje.")
        return
    message = cfg.get("chat_message", "")
    if not message:
        return

    pyautogui.click(int(coords[0]), int(coords[1]))
    time.sleep(0.5)
    if message.isascii() or paste_text is None:
        pyautogui.typewrite(message, interval=0.05)
    else:
        # typewrite no escribe tildes ni ñ: se pega desde el portapapeles.
        paste_text(message)
        pyautogui.hotkey("ctrl", "v")
    pyautogui.press("enter")
    log.info("Mensaje enviado al chat.")


# ==========================
# BOT
# ==========================

class StreamAlerts:
    """Streams ya abiertos, sin importar si avisó Discord o Twitch: el primer aviso gana."""

    def __init__(self):
        self._seen = {}  # canal -> último momento en que se lo supo en vivo
        self._confirmed = set()  # canales que la API ya mostró en vivo

    @property
    def channels(self):
        return list(self._seen)

    def claim(self, channel, ttl, confirmed=False):
        """True si hay que abrir el stream; False si ya se abrió por el otro aviso."""
        now = time.time()
        if channel in self._seen and now - self._seen[channel] < ttl:
            return False
        self._seen[channel] = now
        if confirmed:
            self._confirmed.add(channel)
        else:
            self._confirmed.discard(channel)
        return True

    def update(self, live, ttl):
        """Aplica una respuesta de la API y devuelve los canales que terminaron el stream."""
        now = time.time()
        ended = []
        for channel, seen in list(self._seen.items()):
            if channel in live:
                self._seen[channel] = now
                self._confirmed.add(channel)
            elif channel in self._confirmed:
                ended.append(channel)
                self._confirmed.discard(channel)
                del self._seen[channel]
            elif now - seen >= ttl:
                # Avisó Discord pero la API nunca lo confirmó.
                del self._seen[channel]
        return ended


class BotRunner:
    """Arranca y detiene el bot en un hilo aparte."""

    def __init__(self, cfg: dict, paste_text=None, on_stopped=None, on_event=None, twitch_auth=None):
        self.cfg = dict(cfg)
        self.twitch_auth = twitch_auth
        self.paste_text = paste_text
        self.on_stopped = on_stopped
        # on_event(tipo, datos): "connected" (nombre del bot) y "live" (set de canales en vivo).
        # Se llama desde el hilo del bot.
        self.on_event = on_event
        self.loop = None
        self.client = None
        self.thread = None
        self._alerts = StreamAlerts()
        # Evita que dos streams escriban en pantalla a la vez.
        self._screen_lock = None

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self):
        if self.running:
            return
        self.thread = threading.Thread(target=self._run, name="discord-bot", daemon=True)
        self.thread.start()

    def update_config(self, cfg: dict):
        """Aplica cambios en caliente (canales, mensaje, coordenadas, intervalo)."""
        self.cfg = dict(cfg)

    def _emit(self, kind, data):
        if self.on_event:
            try:
                self.on_event(kind, data)
            except Exception:  # noqa: BLE001
                log.debug("on_event falló", exc_info=True)

    def stop(self):
        if self.loop and self.client and not self.loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.client.close(), self.loop)

    # --- interno ---

    def _run(self):
        try:
            asyncio.run(self._main())
        except discord.LoginFailure:
            log.error("Token de Discord inválido.")
        except discord.PrivilegedIntentsRequired:
            log.error("Activá 'Message Content Intent' en el portal de desarrolladores de Discord (Bot > Privileged Gateway Intents).")
        except OSError as e:  # incluye errores de conexión de aiohttp
            log.error(f"No se pudo conectar a Discord. Revisá tu conexión a internet. ({e})")
        except Exception as e:  # noqa: BLE001 - se muestra cualquier error en el panel
            log.exception(f"El bot se detuvo por un error: {e}")
        finally:
            log.info("Bot detenido.")
            if self.on_stopped:
                self.on_stopped()

    async def _main(self):
        self.loop = asyncio.get_running_loop()
        self._screen_lock = asyncio.Lock()

        intents = discord.Intents.default()
        intents.messages = True
        intents.guilds = True
        intents.message_content = True
        client = discord.Client(intents=intents)
        self.client = client
        monitor_task = None

        @client.event
        async def on_ready():
            nonlocal monitor_task
            log.info(f"Bot conectado como {client.user}")
            self._emit("connected", str(client.user))
            # on_ready puede repetirse tras una reconexión: no duplicar el monitor.
            if monitor_task is None or monitor_task.done():
                monitor_task = asyncio.create_task(self._monitor_streams(client))

        @client.event
        async def on_message(message):
            if message.author == client.user or not self.cfg.get("open_discord_links", True):
                return
            if "@everyone" not in message.content:
                return
            for url in re.findall(r"(https?://\S+)", message.content):
                if is_twitch_url(url):
                    log.info(f"Link de Twitch recibido en Discord: {url}")
                    channel = channel_from_url(url)
                    if channel is None:
                        await self._open(url)
                    elif self._alerts.claim(channel, self._alert_ttl()):
                        await self._open(f"https://www.twitch.tv/{channel}")
                    else:
                        log.info(f"{channel} ya se abrió en esta transmisión; se ignora el aviso repetido.")
                else:
                    log.warning(f"Enlace ignorado por seguridad: {url}")

        try:
            async with client:
                await client.start(self.cfg["discord_token"])
        finally:
            if monitor_task:
                monitor_task.cancel()

    async def _open(self, url):
        async with self._screen_lock:
            await asyncio.to_thread(open_stream_and_send_message, url, self.cfg, self.paste_text)

    def _make_twitch_api(self):
        session = requests.Session()
        auth = self.twitch_auth
        if auth is not None and auth.connected:
            log.info(f"Twitch conectado como {auth.login or 'tu cuenta'}.")
            return TwitchAPI(auth.client_id, auth, session)
        cid, secret = self.cfg.get("twitch_client_id"), self.cfg.get("twitch_client_secret")
        if cid and secret:
            return TwitchAPI(cid, AppToken(cid, secret, session), session)
        return None

    def _interval(self):
        return max(10, int(self.cfg.get("check_interval", 60)))

    def _alert_ttl(self):
        # Con intervalos largos, deja pasar al menos dos consultas.
        return max(ALERT_TTL, 2 * self._interval())

    def _channels(self):
        return [c.strip().lower() for c in self.cfg.get("twitch_channels", []) if c.strip()]

    async def _monitor_streams(self, client):
        twitch = None
        warned = False
        last = None

        while not client.is_closed():
            channels = self._channels()
            interval = self._interval()
            if (len(channels), interval) != last:
                last = (len(channels), interval)
                if channels:
                    log.info(f"Monitoreando {len(channels)} canal(es) cada {interval} s.")
                else:
                    log.warning("No hay canales de Twitch configurados.")

            if twitch is None:
                twitch = self._make_twitch_api()
                if twitch is None:
                    if not warned:
                        log.warning("Twitch no está conectado: conectá tu cuenta en Cuentas para monitorear canales.")
                        warned = True
                    await asyncio.sleep(5)
                    continue
                warned = False

            live = None
            # También se siguen los canales abiertos por Discord, para saber cuándo terminan.
            query = list(dict.fromkeys(channels + self._alerts.channels))
            if query:
                try:
                    live = await asyncio.to_thread(twitch.get_live_streams, query)
                except AuthError as e:
                    log.error(str(e))
                    self._emit("twitch_auth_lost", None)
                    twitch = None
                except Exception as e:  # noqa: BLE001 - red caída, credenciales malas, etc.
                    log.error(f"Error consultando Twitch: {e}")

            if live is not None:
                self._emit("live", {c: live[c].get("title", "") for c in channels if c in live})
                for channel in self._alerts.update(live, self._alert_ttl()):
                    log.info(f"{channel} terminó el stream.")
                for channel in channels:
                    stream = live.get(channel)
                    if stream and self._alerts.claim(channel, self._alert_ttl(), confirmed=True):
                        log.info(f"{channel} está EN VIVO: {stream.get('title', '')}")
                        await self._open(f"https://www.twitch.tv/{channel}")

            await asyncio.sleep(interval)
