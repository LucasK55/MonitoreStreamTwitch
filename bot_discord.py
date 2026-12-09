"""Interfaz del bot de Discord que monitorea streams de Twitch.

Ejecutar con:  python bot_discord.py
"""

import logging
import queue
import sys
import threading
import time
import tkinter.font as tkfont
import webbrowser

import customtkinter as ctk
import requests

from bot_core import BotRunner, resource_path
from config_store import config_path, load_config, save_config
from twitch_auth import TWITCH_PUBLIC_CLIENT_ID, AuthError, DeviceFlowPending, TwitchAuth
from ui_anim import AnimatedButton, Pulser, Tween, cancel_slide, mix, slide_in

CAPTURE_SECONDS = 5
APP_VERSION = "2.1"

# Paleta inspirada en Twitch
PURPLE = "#9146FF"
PURPLE_HOVER = "#772CE8"
BG = "#0E0E10"
CARD = "#18181B"
FIELD = "#1F1F23"
FIELD_HOVER = "#26262C"
BORDER = "#2F2F35"
TEXT = "#EFEFF1"
MUTED = "#ADADB8"
DIM = "#53535F"
RED = "#EB0400"
GREEN = "#00F593"
AMBER = "#FFB31A"

URL_DISCORD_DEV = "https://discord.com/developers/applications"
URL_TWITCH_DEV = "https://dev.twitch.tv/console/apps"


def pick_font(*candidates):
    families = set(tkfont.families())
    for name in candidates:
        if name in families:
            return name
    return "TkDefaultFont"


class QueueHandler(logging.Handler):
    """Manda los logs del bot a una cola que la ventana lee periódicamente."""

    def __init__(self, q):
        super().__init__()
        self.q = q

    def emit(self, record):
        self.q.put((record.levelno, record.created, record.getMessage()))


class App(ctk.CTk):
    def __init__(self):
        ctk.set_appearance_mode("dark")
        super().__init__(fg_color=BG)
        self.title("Stream Monitor")
        self.geometry("1000x660")
        self.minsize(900, 600)
        if sys.platform == "win32":
            # CustomTkinter pone su propio ícono al arrancar: se reemplaza después.
            self.after(250, self._set_icon)

        self.ui_font = pick_font("Segoe UI", "Inter", "Helvetica Neue", "Arial")
        self.mono_font = pick_font("Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Courier New")

        self.log_queue = queue.Queue()
        root_logger = logging.getLogger()
        root_logger.addHandler(QueueHandler(self.log_queue))
        root_logger.setLevel(logging.INFO)
        logging.getLogger("discord").setLevel(logging.WARNING)

        self.cfg = load_config()
        self.twitch_auth = TwitchAuth()
        self._device_flow = None
        self._device_cancel = None
        self._new_channel = None
        self.pulser = Pulser(self)
        self._current_page = None
        self.channels = list(self.cfg["twitch_channels"])
        self.live = {}
        self.runner = None
        self.bot_state = "stopped"  # stopped | starting | running | stopping
        self._save_job = None
        self._loading = True

        self._build_sidebar()
        self.content = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        self.content.pack(side="left", fill="both", expand=True, padx=24, pady=20)
        self.pages = {
            "Panel": self._build_panel(),
            "Cuentas": self._build_accounts(),
            "Chat y opciones": self._build_chat(),
        }
        self._load_into_form()
        self._loading = False
        self.show_page("Panel")
        self._refresh_channels()
        self._refresh_status()
        self._refresh_twitch_account()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._poll_logs)
        logging.info(f"Configuración: {config_path()}")
        if not self.cfg["discord_token"]:
            logging.info("Primero cargá tu token de Discord y conectá Twitch en la sección Cuentas.")

    def _set_icon(self):
        try:
            self.iconbitmap(resource_path("icon.ico"))
        except Exception:  # noqa: BLE001 - el ícono es solo estético
            pass

    def F(self, size=13, weight="normal"):
        return ctk.CTkFont(self.ui_font, size, weight)

    # ======================================================
    # Estructura
    # ======================================================

    def _build_sidebar(self):
        side = ctk.CTkFrame(self, width=210, fg_color=CARD, corner_radius=0)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        ctk.CTkLabel(side, text="●  Stream Monitor", font=self.F(17, "bold"), text_color=PURPLE).pack(
            anchor="w", padx=20, pady=(22, 26))
        self.nav = {}
        for name in ("Panel", "Cuentas", "Chat y opciones"):
            b = AnimatedButton(side, fg_color=CARD, hover_color=FIELD_HOVER, text=name, anchor="w",
                               font=self.F(14), height=38, corner_radius=8, text_color=MUTED,
                               command=lambda n=name: self.show_page(n))
            b.pack(fill="x", padx=12, pady=3)
            self.nav[name] = b
        ctk.CTkLabel(side, text=f"v{APP_VERSION}", font=self.F(11), text_color=DIM).pack(side="bottom", pady=(0, 14))
        self.lbl_saved = ctk.CTkLabel(side, text="", font=self.F(11), text_color=DIM)
        self.lbl_saved.pack(side="bottom")

    def show_page(self, name):
        if name == self._current_page:
            return
        for n, page in self.pages.items():
            active = n == name
            if not active:
                cancel_slide(page)
                page.place_forget()
            self.nav[n].set_colors(PURPLE if active else CARD, PURPLE_HOVER if active else FIELD_HOVER,
                                   animate=self._current_page is not None)
            self.nav[n].configure(text_color="white" if active else MUTED)
        first = self._current_page is None
        self._current_page = name
        page = self.pages[name]
        page.lift()
        if first:
            page.place(x=0, y=0, relwidth=1, relheight=1)
        else:
            slide_in(page)

    def _card(self, parent, title=None, **kw):
        card = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=12, **kw)
        if title:
            ctk.CTkLabel(card, text=title, font=self.F(15, "bold"), text_color=TEXT).pack(
                anchor="w", padx=16, pady=(14, 8))
        return card

    def _page_header(self, page, title, subtitle=None):
        top = ctk.CTkFrame(page, fg_color="transparent")
        top.pack(fill="x")
        ctk.CTkLabel(top, text=title, font=self.F(24, "bold"), text_color=TEXT).pack(side="left")
        if subtitle:
            ctk.CTkLabel(page, text=subtitle, font=self.F(13), text_color=MUTED, justify="left").pack(
                anchor="w", pady=(2, 14))
        return top

    def _entry(self, parent, **kw):
        return ctk.CTkEntry(parent, fg_color=FIELD, border_color=BORDER, text_color=TEXT, height=36,
                            font=self.F(13), **kw)

    # ---------------- Panel ----------------

    def _build_panel(self):
        page = ctk.CTkFrame(self.content, fg_color=BG, corner_radius=0)
        top = self._page_header(page, "Panel")
        self.btn_stop = AnimatedButton(top, fg_color=FIELD, hover_color=FIELD_HOVER, text="■  Detener", width=110,
                                       height=38, font=self.F(14), command=self._stop_bot)
        self.btn_stop.pack(side="right")
        self.btn_start = AnimatedButton(top, fg_color=PURPLE, hover_color=PURPLE_HOVER, text="▶  Iniciar bot",
                                        width=150, height=38, font=self.F(14, "bold"), command=self._start_bot)
        self.btn_start.pack(side="right", padx=8)

        stats = ctk.CTkFrame(page, fg_color="transparent")
        stats.pack(fill="x", pady=16)
        self.stat_values = {}
        for i, key in enumerate(("Estado", "Canales", "En vivo ahora")):
            f = self._card(stats)
            f.pack(side="left", expand=True, fill="x", padx=(0 if i == 0 else 10, 0))
            ctk.CTkLabel(f, text=key, font=self.F(12), text_color=MUTED).pack(anchor="w", padx=16, pady=(12, 0))
            v = ctk.CTkLabel(f, text="", font=self.F(18, "bold"), text_color=TEXT)
            v.pack(anchor="w", padx=16, pady=(0, 12))
            self.stat_values[key] = v

        body = ctk.CTkFrame(page, fg_color="transparent")
        body.pack(fill="both", expand=True)

        ch = self._card(body, "Canales", width=300)
        ch.pack(side="left", fill="y", padx=(0, 10))
        ch.pack_propagate(False)
        add = ctk.CTkFrame(ch, fg_color="transparent")
        add.pack(side="bottom", fill="x", padx=12, pady=12)
        self.ent_channel = self._entry(add, placeholder_text="Agregar canal o link…")
        self.ent_channel.pack(side="left", fill="x", expand=True)
        self.ent_channel.bind("<Return>", lambda e: self._add_channel())
        AnimatedButton(add, fg_color=PURPLE, hover_color=PURPLE_HOVER, text="+", width=36, height=36,
                       font=self.F(16, "bold"), command=self._add_channel).pack(side="left", padx=(6, 0))
        self.channel_list = ctk.CTkScrollableFrame(ch, fg_color="transparent")
        self.channel_list.pack(fill="both", expand=True, padx=4)

        lg = self._card(body, "Actividad")
        lg.pack(side="left", fill="both", expand=True)
        self.txt_log = ctk.CTkTextbox(lg, fg_color=FIELD, text_color=TEXT, corner_radius=8, wrap="word",
                                      font=ctk.CTkFont(self.mono_font, 12))
        self.txt_log.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.txt_log.tag_config("time", foreground=DIM)
        self.txt_log.tag_config("live", foreground="#FF5C5C")
        self.txt_log.tag_config("ok", foreground=GREEN)
        self.txt_log.tag_config("warn", foreground=AMBER)
        self.txt_log.tag_config("error", foreground="#FF5C5C")
        self.txt_log.configure(state="disabled")
        return page

    # ---------------- Cuentas ----------------

    def _build_accounts(self):
        page = ctk.CTkFrame(self.content, fg_color=BG, corner_radius=0)
        self._page_header(page, "Cuentas", "Las claves se guardan solo en esta PC, nunca en el repositorio.")

        self.var_discord = ctk.StringVar()
        self.var_client_id = ctk.StringVar()
        self.var_secret = ctk.StringVar()

        card = self._card(page, "Discord")
        card.pack(fill="x")
        self.ent_discord = self._field(card, "Token del bot", self.var_discord, secret=True)
        self._link(card, "Abrir portal de desarrolladores de Discord", URL_DISCORD_DEV,
                   "Activá 'Message Content Intent' en Bot › Privileged Gateway Intents.")

        self._build_twitch_card(page)

        self.var_show = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(page, text="Mostrar claves", variable=self.var_show, progress_color=PURPLE,
                      font=self.F(13), text_color=MUTED, command=self._toggle_secrets).pack(anchor="w", pady=4)
        return page

    def _build_twitch_card(self, page):
        card = self._card(page, "Twitch")
        card.pack(fill="x", pady=12)

        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(0, 6))
        self.tw_dot = ctk.CTkLabel(row, text="●", font=self.F(16), text_color=DIM)
        self.tw_dot.pack(side="left")
        self.tw_status = ctk.CTkLabel(row, text="", font=self.F(14), text_color=TEXT)
        self.tw_status.pack(side="left", padx=8)
        self.btn_twitch = AnimatedButton(row, fg_color=PURPLE, hover_color=PURPLE_HOVER, text="Conectar con Twitch",
                                         width=180, height=36, font=self.F(13, "bold"), command=self._twitch_button)
        self.btn_twitch.pack(side="right")

        # Caja con el código para twitch.tv/activate (se muestra durante la conexión)
        self.tw_code_box = ctk.CTkFrame(card, fg_color=FIELD, corner_radius=10)
        ctk.CTkLabel(self.tw_code_box, text="Entrá a twitch.tv/activate (se abrió en tu navegador) y escribí este código:",
                     font=self.F(13), text_color=MUTED).pack(anchor="w", padx=14, pady=(12, 2))
        code_row = ctk.CTkFrame(self.tw_code_box, fg_color="transparent")
        code_row.pack(fill="x", padx=14, pady=(0, 4))
        self.tw_code = ctk.CTkLabel(code_row, text="", font=ctk.CTkFont(self.mono_font, 30, "bold"), text_color=PURPLE)
        self.tw_code.pack(side="left")
        self.btn_tw_cancel = AnimatedButton(code_row, fg_color=CARD, hover_color=FIELD_HOVER, text="Cancelar",
                                            width=90, height=32, font=self.F(12), command=self._cancel_device_flow)
        self.btn_tw_cancel.pack(side="right")
        self.btn_tw_open = AnimatedButton(code_row, fg_color=CARD, hover_color=FIELD_HOVER, text="Abrir página ↗",
                                          width=120, height=32, font=self.F(12), command=self._open_activate)
        self.btn_tw_open.pack(side="right", padx=6)
        self.btn_tw_copy = AnimatedButton(code_row, fg_color=CARD, hover_color=FIELD_HOVER, text="Copiar código",
                                          width=120, height=32, font=self.F(12), command=self._copy_device_code)
        self.btn_tw_copy.pack(side="right")
        self.tw_wait = ctk.CTkLabel(self.tw_code_box, text="", font=self.F(12), text_color=DIM)
        self.tw_wait.pack(anchor="w", padx=14, pady=(0, 12))

        # Opciones avanzadas: Client ID propio y modo anterior con Client Secret
        self.tw_adv_link = ctk.CTkLabel(card, text="Opciones avanzadas ▸", font=self.F(12), text_color=DIM,
                                        cursor="hand2")
        self.tw_adv_link.pack(anchor="w", padx=16, pady=(4, 12))
        self.tw_adv_link.bind("<Button-1>", lambda e: self._toggle_advanced())
        self.tw_adv_link.bind("<Enter>", lambda e: Tween.color(self.tw_adv_link, "text_color", DIM, MUTED, 150))
        self.tw_adv_link.bind("<Leave>", lambda e: Tween.color(self.tw_adv_link, "text_color", MUTED, DIM, 200))
        self.tw_adv = ctk.CTkFrame(card, fg_color="transparent")
        ctk.CTkLabel(self.tw_adv, text="Solo si querés usar tu propia app de Twitch. Si cargás también el Client Secret "
                     "y no conectás tu cuenta, se usa el modo anterior.", font=self.F(12), text_color=DIM,
                     wraplength=620, justify="left").pack(anchor="w", padx=16, pady=(0, 4))
        self._field(self.tw_adv, "Client ID", self.var_client_id)
        self.ent_secret = self._field(self.tw_adv, "Client Secret", self.var_secret, secret=True)
        self._link(self.tw_adv, "Abrir consola de desarrolladores de Twitch", URL_TWITCH_DEV)

    def _toggle_advanced(self, show=None):
        visible = self.tw_adv.winfo_ismapped()
        if show is None:
            show = not visible
        if show and not visible:
            self.tw_adv.pack(fill="x", after=self.tw_adv_link, pady=(0, 6))
        elif not show and visible:
            self.tw_adv.pack_forget()
        self.tw_adv_link.configure(text="Opciones avanzadas ▾" if show else "Opciones avanzadas ▸")

    def _field(self, card, label, var, secret=False):
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=4)
        ctk.CTkLabel(row, text=label, font=self.F(13), text_color=MUTED, width=120, anchor="w").pack(side="left")
        e = self._entry(row, textvariable=var, show="•" if secret else "")
        e.pack(side="left", fill="x", expand=True)
        var.trace_add("write", lambda *a: self._schedule_save())
        return e

    def _link(self, card, text, url, hint=None):
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(4, 14))
        lbl = ctk.CTkLabel(row, text=text + " ↗", font=self.F(12, "bold"), text_color=PURPLE, cursor="hand2")
        lbl.pack(side="left")
        lbl.bind("<Button-1>", lambda e: webbrowser.open(url))
        if hint:
            ctk.CTkLabel(row, text="  ·  " + hint, font=self.F(12), text_color=DIM).pack(side="left")

    def _toggle_secrets(self):
        char = "" if self.var_show.get() else "•"
        self.ent_discord.configure(show=char)
        self.ent_secret.configure(show=char)

    # ---------------- Chat y opciones ----------------

    def _build_chat(self):
        page = ctk.CTkFrame(self.content, fg_color=BG, corner_radius=0)
        self._page_header(page, "Chat y opciones", "Qué hace el bot cuando un canal sale en vivo.")

        self.var_message = ctk.StringVar()
        self.var_x = ctk.StringVar()
        self.var_y = ctk.StringVar()
        self.var_interval = ctk.IntVar(value=60)
        self.var_sound = ctk.BooleanVar()
        self.var_links = ctk.BooleanVar()

        card = self._card(page, "Mensaje")
        card.pack(fill="x")
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(0, 16))
        self._entry(row, textvariable=self.var_message, placeholder_text="Ej: ¡Primero!").pack(fill="x")
        self.var_message.trace_add("write", lambda *a: self._schedule_save())

        card = self._card(page, "Posición del chat en pantalla")
        card.pack(fill="x", pady=12)
        ctk.CTkLabel(card, text="Abrí un stream, tocá Capturar y en 5 segundos poné el mouse sobre la caja del chat.",
                     font=self.F(12), text_color=DIM).pack(anchor="w", padx=16)
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(8, 16))
        for label, var in (("X", self.var_x), ("Y", self.var_y)):
            ctk.CTkLabel(row, text=label, font=self.F(13), text_color=MUTED).pack(side="left", padx=(0, 6))
            e = self._entry(row, textvariable=var, width=80)
            e.pack(side="left", padx=(0, 14))
            var.trace_add("write", lambda *a: self._schedule_save())
        self.btn_capture = AnimatedButton(row, fg_color=PURPLE, hover_color=PURPLE_HOVER, text="Capturar posición",
                                          height=36, font=self.F(13, "bold"), command=self._start_capture)
        self.btn_capture.pack(side="left")
        self.lbl_coords_err = ctk.CTkLabel(row, text="", font=self.F(12), text_color="#FF5C5C")
        self.lbl_coords_err.pack(side="left", padx=10)

        card = self._card(page, "Opciones")
        card.pack(fill="x")
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(0, 8))
        ctk.CTkLabel(row, text="Revisar cada", font=self.F(13), text_color=MUTED).pack(side="left")
        ctk.CTkSlider(row, from_=10, to=600, number_of_steps=59, variable=self.var_interval, width=260,
                      button_color=PURPLE, button_hover_color=PURPLE_HOVER, progress_color=PURPLE,
                      command=lambda v: self._on_interval()).pack(side="left", padx=12)
        self.lbl_interval = ctk.CTkLabel(row, text="", font=self.F(13, "bold"), text_color=TEXT)
        self.lbl_interval.pack(side="left")
        for text, var in (("Reproducir sonido al abrir un stream", self.var_sound),
                          ("Abrir links de Twitch que lleguen a Discord con @everyone", self.var_links)):
            ctk.CTkSwitch(card, text=text, variable=var, progress_color=PURPLE, font=self.F(13),
                          text_color=TEXT, command=self._schedule_save).pack(anchor="w", padx=16, pady=6)
        ctk.CTkFrame(card, height=8, fg_color="transparent").pack()
        return page

    def _on_interval(self):
        self.lbl_interval.configure(text=f"{self.var_interval.get()} s")
        self._schedule_save()

    # ======================================================
    # Configuración
    # ======================================================

    def _load_into_form(self):
        c = self.cfg
        self.var_discord.set(c["discord_token"])
        self.var_client_id.set(c["twitch_client_id"])
        self.var_secret.set(c["twitch_client_secret"])
        self.var_message.set(c["chat_message"])
        self.var_interval.set(int(c["check_interval"]))
        self.lbl_interval.configure(text=f"{int(c['check_interval'])} s")
        coords = c.get("chat_click_coords") or ["", ""]
        self.var_x.set(str(coords[0]))
        self.var_y.set(str(coords[1]))
        self.var_sound.set(bool(c["play_sound"]))
        self.var_links.set(bool(c["open_discord_links"]))

    def _read_form(self):
        x, y = self.var_x.get().strip(), self.var_y.get().strip()
        coords = self.cfg.get("chat_click_coords")
        if not x and not y:
            coords = None
            self.lbl_coords_err.configure(text="")
        else:
            try:
                coords = [int(x), int(y)]
                self.lbl_coords_err.configure(text="")
            except ValueError:
                self.lbl_coords_err.configure(text="Tienen que ser números")
        return {
            "discord_token": self.var_discord.get().strip(),
            "twitch_client_id": self.var_client_id.get().strip(),
            "twitch_client_secret": self.var_secret.get().strip(),
            "twitch_channels": list(self.channels),
            "chat_message": self.var_message.get(),
            "chat_click_coords": coords,
            "check_interval": int(self.var_interval.get()),
            "open_discord_links": bool(self.var_links.get()),
            "play_sound": bool(self.var_sound.get()),
        }

    def _schedule_save(self):
        if self._loading:
            return
        if self._save_job:
            self.after_cancel(self._save_job)
        self._save_job = self.after(600, self._save)

    def _save(self):
        self._save_job = None
        cfg = self._read_form()
        try:
            save_config(cfg)
        except OSError as e:
            self.lbl_saved.configure(text="No se pudo guardar", text_color="#FF5C5C")
            logging.error(f"No se pudo guardar la configuración: {e}")
            return None
        self.cfg = cfg
        if self.runner and self.runner.running:
            self.runner.update_config(cfg)
        if not self._device_flow:
            self._refresh_twitch_account()
        self.lbl_saved.configure(text="✓ Cambios guardados", text_color=GREEN)
        Tween.color(self.lbl_saved, "text_color", GREEN, DIM, 1200)
        self.after(2500, lambda: self.lbl_saved.configure(text=""))
        return cfg

    # ======================================================
    # Canales
    # ======================================================

    @staticmethod
    def _normalize_channel(text):
        name = text.strip().lstrip("@").lower()
        if "twitch.tv/" in name:
            name = name.split("twitch.tv/", 1)[1]
        return name.split("/")[0].split("?")[0].strip()

    def _add_channel(self):
        raw = self.ent_channel.get()
        added = False
        for part in raw.replace(",", " ").split():
            name = self._normalize_channel(part)
            if name and name not in self.channels:
                self.channels.append(name)
                self._new_channel = name
                added = True
        self.ent_channel.delete(0, "end")
        if added:
            self._refresh_channels()
            self._save()

    def _remove_channel(self, name):
        if name in self.channels:
            self.channels.remove(name)
            self.live.pop(name, None)
            self._refresh_channels()
            self._save()

    def _refresh_channels(self):
        for w in self.channel_list.winfo_children():
            w.destroy()
        if not self.channels:
            ctk.CTkLabel(self.channel_list, text="Todavía no agregaste canales.", font=self.F(12),
                         text_color=DIM).pack(anchor="w", padx=8, pady=8)
        # Los que están en vivo primero.
        for name in sorted(self.channels, key=lambda n: (n not in self.live, n)):
            is_live = name in self.live
            row = ctk.CTkFrame(self.channel_list, fg_color=FIELD, corner_radius=8, height=38)
            row.pack(fill="x", padx=4, pady=3)
            row.pack_propagate(False)
            dot = ctk.CTkLabel(row, text="●", text_color=RED if is_live else DIM, font=self.F(14))
            dot.pack(side="left", padx=(10, 6))
            if is_live:
                self.pulser.add(dot, "text_color", RED, mix(RED, FIELD, 0.6))
            highlight = name == self._new_channel
            lbl = ctk.CTkLabel(row, text=name, font=self.F(13), text_color=TEXT, cursor="hand2")
            lbl.pack(side="left")
            lbl.bind("<Button-1>", lambda e, n=name: webbrowser.open(f"https://www.twitch.tv/{n}"))
            btn_x = AnimatedButton(row, fg_color=FIELD, hover_color="#3A1F24", text="✕", width=26, height=26,
                                   text_color=DIM, font=self.F(12), command=lambda n=name: self._remove_channel(n))
            btn_x.pack(side="right", padx=4)
            if highlight:
                # El canal recién agregado se ilumina y se apaga suavemente.
                start = mix(PURPLE, FIELD, 0.35)
                Tween.color(row, "fg_color", start, FIELD, 900)
                Tween.color(btn_x, "fg_color", start, FIELD, 900)
            if is_live:
                badge = ctk.CTkLabel(row, text="EN VIVO", font=self.F(10, "bold"), fg_color=RED, text_color="white",
                                     corner_radius=4, width=58, height=18)
                badge.pack(side="right", padx=2)
                self.pulser.add(badge, "fg_color", RED, "#A30300")
        self._new_channel = None
        self._refresh_status()

    # ======================================================
    # Estado
    # ======================================================

    def _refresh_status(self):
        state_text = {
            "stopped": ("Detenido", MUTED),
            "starting": ("Conectando…", AMBER),
            "running": ("En ejecución", GREEN),
            "stopping": ("Deteniendo…", AMBER),
        }[self.bot_state]
        lbl_state = self.stat_values["Estado"]
        lbl_state.configure(text=state_text[0], text_color=state_text[1])
        if self.bot_state == "running":
            self.pulser.add(lbl_state, "text_color", GREEN, mix(GREEN, CARD, 0.45))
        else:
            self.pulser.remove(lbl_state)
        n = len(self.channels)
        self.stat_values["Canales"].configure(text=f"{n} monitoreado{'s' if n != 1 else ''}")
        live = len(self.live) if self.bot_state == "running" else 0
        self.stat_values["En vivo ahora"].configure(text=str(live) if self.bot_state == "running" else "—",
                                                    text_color=RED if live else TEXT)
        busy = self.bot_state != "stopped"
        self.btn_start.configure(state="disabled" if busy else "normal")
        self.btn_start.set_colors(FIELD if busy else PURPLE, FIELD if busy else PURPLE_HOVER)
        if not busy:
            self.btn_start.configure(text="▶  Iniciar bot")
        elif self.bot_state == "running":
            self.btn_start.configure(text="●  En marcha")
        stop_ok = self.bot_state in ("starting", "running")
        self.btn_stop.configure(state="normal" if stop_ok else "disabled",
                                text_color=TEXT if stop_ok else DIM)

    def _starting_dots(self, i=0):
        if self.bot_state != "starting":
            return
        self.btn_start.configure(text="Conectando" + "." * (i % 4))
        self.after(350, self._starting_dots, i + 1)

    def _set_state(self, state):
        self.bot_state = state
        if state == "stopped":
            self.live = {}
            self._refresh_channels()
        self._refresh_status()

    def _on_bot_event(self, kind, data):
        # Llega desde el hilo del bot: se pasa al hilo de la ventana.
        self.after(0, self._handle_bot_event, kind, data)

    def _handle_bot_event(self, kind, data):
        if kind == "connected":
            self._set_state("running")
        elif kind == "twitch_auth_lost":
            self._refresh_twitch_account()
        elif kind == "live":
            if set(data) != set(self.live):
                self.live = dict(data)
                self._refresh_channels()
            else:
                self.live = dict(data)

    # ======================================================
    # Cuenta de Twitch (Device Code Flow)
    # ======================================================

    def _twitch_client_id(self):
        return self.var_client_id.get().strip() or TWITCH_PUBLIC_CLIENT_ID

    def _refresh_twitch_account(self):
        auth = self.twitch_auth
        self.pulser.remove(self.tw_dot)
        if self._device_flow:
            self.tw_dot.configure(text_color=AMBER)
            self.pulser.add(self.tw_dot, "text_color", AMBER, mix(AMBER, CARD, 0.7))
            self.tw_status.configure(text="Esperando autorización…", text_color=TEXT)
            self.btn_twitch.pack_forget()
            return
        if not self.btn_twitch.winfo_ismapped():
            self.btn_twitch.pack(side="right")
        self.btn_twitch.configure(state="normal")
        if auth.connected:
            self.tw_dot.configure(text_color=GREEN)
            self.tw_status.configure(text=f"Conectado como {auth.login or 'tu cuenta'}", text_color=TEXT)
            self.btn_twitch.configure(text="Desconectar", text_color=TEXT)
            self.btn_twitch.set_colors(FIELD, "#3A1F24")
        else:
            legacy = self.var_client_id.get().strip() and self.var_secret.get().strip()
            self.tw_dot.configure(text_color=PURPLE if legacy else DIM)
            self.tw_status.configure(text="Usando Client ID y Secret propios" if legacy else "No conectado",
                                     text_color=MUTED)
            self.btn_twitch.configure(text="Conectar con Twitch", text_color="white")
            self.btn_twitch.set_colors(PURPLE, PURPLE_HOVER)

    def _twitch_button(self):
        if self.twitch_auth.connected:
            self._disconnect_twitch()
        else:
            self._connect_twitch()

    def _run_bg(self, fn, on_ok, on_err):
        """Corre fn en un hilo y devuelve el resultado al hilo de la ventana."""
        def worker():
            try:
                result = fn()
            except Exception as e:  # noqa: BLE001
                self.after(0, on_err, e)
            else:
                self.after(0, on_ok, result)
        threading.Thread(target=worker, daemon=True).start()

    def _connect_twitch(self):
        client_id = self._twitch_client_id()
        if not client_id:
            self.tw_status.configure(text="Falta el Client ID de la app (ver Opciones avanzadas)", text_color=AMBER)
            self._toggle_advanced(True)
            return
        self.btn_twitch.configure(state="disabled", text="Pidiendo código…")
        self._run_bg(lambda: self.twitch_auth.start_device_flow(client_id),
                     self._show_device_code, self._on_twitch_error)

    def _show_device_code(self, flow):
        self._device_flow = flow
        self._device_cancel = threading.Event()
        self.tw_code.configure(text=flow["user_code"])
        self.tw_code_box.pack(fill="x", padx=16, pady=(4, 8), after=self.tw_status.master)
        Tween.color(self.tw_code, "text_color", FIELD, PURPLE, 450)
        self._refresh_twitch_account()
        self._open_activate()
        logging.info(f"Código para Twitch: {flow['user_code']} (en {flow['verification_uri']})")
        self._wait_dots(0)
        cancel = self._device_cancel
        deadline = time.time() + int(flow.get("expires_in", 1800))
        interval = max(2, int(flow.get("interval", 5)))

        def poll():
            while not cancel.is_set():
                if time.time() > deadline:
                    raise AuthError("El código venció. Probá conectar de nuevo.")
                cancel.wait(interval)
                if cancel.is_set():
                    return None
                try:
                    return self.twitch_auth.poll_device_token(flow)
                except DeviceFlowPending:
                    continue
            return None

        def ok(login):
            if cancel.is_set():
                return
            self._end_device_flow()
            logging.info(f"Twitch conectado como {login}.")
            Tween.color(self.tw_dot, "text_color", PURPLE, GREEN, 600)

        def err(e):
            if not cancel.is_set():
                self._end_device_flow()
                self._on_twitch_error(e)

        self._run_bg(poll, ok, err)

    def _wait_dots(self, i):
        if not self._device_flow:
            self.tw_wait.configure(text="")
            return
        self.tw_wait.configure(text="Esperando que autorices en Twitch" + "." * (i % 4))
        self.after(400, self._wait_dots, i + 1)

    def _open_activate(self):
        if self._device_flow:
            webbrowser.open(self._device_flow.get("verification_uri") or "https://www.twitch.tv/activate")

    def _copy_device_code(self):
        if self._device_flow:
            self.clipboard_clear()
            self.clipboard_append(self._device_flow["user_code"])
            self.btn_tw_copy.configure(text="¡Copiado!")
            self.after(1500, lambda: self.btn_tw_copy.configure(text="Copiar código"))

    def _cancel_device_flow(self):
        if self._device_cancel:
            self._device_cancel.set()
        self._end_device_flow()

    def _end_device_flow(self):
        self._device_flow = None
        self.tw_code_box.pack_forget()
        self._refresh_twitch_account()

    def _on_twitch_error(self, e):
        self._refresh_twitch_account()
        if isinstance(e, AuthError):
            msg = str(e)
        elif isinstance(e, requests.RequestException):
            msg = "No se pudo conectar con Twitch. Revisá tu conexión a internet."
            logging.error(f"{msg} ({e})")
        else:
            msg = f"No se pudo conectar con Twitch: {e}"
        if not isinstance(e, requests.RequestException):
            logging.error(msg)
        self.tw_status.configure(text=msg, text_color="#FF5C5C")

    def _disconnect_twitch(self):
        self.btn_twitch.configure(state="disabled", text="Desconectando…")
        self._run_bg(self.twitch_auth.logout, lambda _r: self._after_logout(), lambda e: self._after_logout())

    def _after_logout(self):
        logging.info("Cuenta de Twitch desconectada.")
        self._refresh_twitch_account()

    # ======================================================
    # Captura de coordenadas
    # ======================================================

    def _start_capture(self):
        self.btn_capture.configure(state="disabled")
        logging.info(f"Mové el mouse al campo de chat de Twitch. Capturando en {CAPTURE_SECONDS} s…")
        self._capture_tick(CAPTURE_SECONDS)

    def _capture_tick(self, remaining):
        if remaining > 0:
            self.btn_capture.configure(text=f"Capturando en {remaining}…")
            self.after(1000, self._capture_tick, remaining - 1)
            return
        try:
            import pyautogui
            x, y = pyautogui.position()
        except Exception:  # noqa: BLE001 - sin pyautogui se usa la posición que da Tk
            x, y = self.winfo_pointerxy()
        self.var_x.set(str(x))
        self.var_y.set(str(y))
        self.btn_capture.configure(text="Capturar posición", state="normal")
        logging.info(f"Posición del chat guardada: x={x}, y={y}")

    # ======================================================
    # Bot
    # ======================================================

    def _paste_text(self, text):
        """Llamado desde el hilo del bot: copia texto al portapapeles desde el hilo de Tk."""
        done = threading.Event()

        def do():
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update()
            done.set()

        self.after(0, do)
        done.wait(timeout=3)

    def _start_bot(self):
        cfg = self._save()
        if cfg is None:
            return
        if not cfg["discord_token"]:
            logging.error("Falta el token de Discord. Cargalo en la sección Cuentas.")
            self.show_page("Cuentas")
            return
        if not cfg["chat_click_coords"]:
            logging.warning("No hay posición del chat: se abrirán los streams pero no se escribirá el mensaje.")
        self.runner = BotRunner(cfg, paste_text=self._paste_text, on_event=self._on_bot_event,
                                twitch_auth=self.twitch_auth,
                                on_stopped=lambda: self.after(0, self._set_state, "stopped"))
        if not self.twitch_auth.connected and not (cfg["twitch_client_id"] and cfg["twitch_client_secret"]):
            logging.warning("Twitch no está conectado: solo se escucharán links de Discord hasta que lo conectes.")
        self._set_state("starting")
        self._starting_dots()
        logging.info("Iniciando bot…")
        self.runner.start()

    def _stop_bot(self):
        if self.runner and self.runner.running:
            self._set_state("stopping")
            self.runner.stop()

    # ======================================================
    # Registro
    # ======================================================

    @staticmethod
    def _tag_for(level, msg):
        if level >= logging.ERROR:
            return "error"
        if level >= logging.WARNING:
            return "warn"
        if "EN VIVO" in msg:
            return "live"
        if "enviado" in msg or "conectado" in msg or "guardada" in msg:
            return "ok"
        return None

    def _poll_logs(self):
        items = []
        while True:
            try:
                items.append(self.log_queue.get_nowait())
            except queue.Empty:
                break
        if items:
            self.txt_log.configure(state="normal")
            for level, created, msg in items:
                self.txt_log.insert("end", time.strftime("%H:%M:%S  ", time.localtime(created)), "time")
                tag = self._tag_for(level, msg)
                self.txt_log.insert("end", msg + "\n", tag) if tag else self.txt_log.insert("end", msg + "\n")
            excess = int(self.txt_log.index("end-1c").split(".")[0]) - 1000
            if excess > 0:
                self.txt_log.delete("1.0", f"{excess + 1}.0")
            self.txt_log.see("end")
            self.txt_log.configure(state="disabled")
        self.after(200, self._poll_logs)

    def _on_close(self):
        if self._device_cancel:
            self._device_cancel.set()
        if self._save_job:
            self.after_cancel(self._save_job)
            self._save()
        if self.runner and self.runner.running:
            self.runner.stop()
            self.runner.thread.join(timeout=5)
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
