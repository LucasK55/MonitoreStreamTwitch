"""Ventana de configuración del bot de Discord que monitorea streams de Twitch.

Ejecutar con:  python bot_discord.py
"""

import logging
import queue
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk

from bot_core import BotRunner
from config_store import config_path, load_config, save_config

CAPTURE_SECONDS = 5


class QueueHandler(logging.Handler):
    """Manda los logs del bot a una cola que la ventana lee periódicamente."""

    def __init__(self, q):
        super().__init__()
        self.q = q

    def emit(self, record):
        self.q.put(self.format(record))


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Monitor de Streams de Twitch")
        self.minsize(620, 560)

        self.log_queue = queue.Queue()
        handler = QueueHandler(self.log_queue)
        handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
        root_logger = logging.getLogger()
        root_logger.addHandler(handler)
        root_logger.setLevel(logging.INFO)
        logging.getLogger("discord").setLevel(logging.WARNING)

        self.runner = None
        self.cfg = load_config()
        self._build()
        self._load_into_form()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._poll_logs)
        logging.info(f"📁 Configuración: {config_path()}")

    # ---------- interfaz ----------

    def _build(self):
        pad = {"padx": 6, "pady": 3}
        form = ttk.LabelFrame(self, text="Configuración")
        form.pack(fill="x", padx=10, pady=(10, 5))
        form.columnconfigure(1, weight=1)

        self.var_discord = tk.StringVar()
        self.var_client_id = tk.StringVar()
        self.var_secret = tk.StringVar()
        self.var_message = tk.StringVar()
        self.var_interval = tk.StringVar()
        self.var_x = tk.StringVar()
        self.var_y = tk.StringVar()
        self.var_links = tk.BooleanVar()
        self.var_sound = tk.BooleanVar()
        self.var_show = tk.BooleanVar(value=False)

        row = 0
        ttk.Label(form, text="Token de Discord").grid(row=row, column=0, sticky="w", **pad)
        self.ent_discord = ttk.Entry(form, textvariable=self.var_discord, show="•")
        self.ent_discord.grid(row=row, column=1, columnspan=3, sticky="ew", **pad)

        row += 1
        ttk.Label(form, text="Twitch Client ID").grid(row=row, column=0, sticky="w", **pad)
        ttk.Entry(form, textvariable=self.var_client_id).grid(row=row, column=1, columnspan=3, sticky="ew", **pad)

        row += 1
        ttk.Label(form, text="Twitch Client Secret").grid(row=row, column=0, sticky="w", **pad)
        self.ent_secret = ttk.Entry(form, textvariable=self.var_secret, show="•")
        self.ent_secret.grid(row=row, column=1, columnspan=2, sticky="ew", **pad)
        ttk.Checkbutton(form, text="Mostrar", variable=self.var_show, command=self._toggle_secrets).grid(
            row=row, column=3, sticky="w", **pad)

        row += 1
        ttk.Label(form, text="Canales de Twitch\n(uno por línea)").grid(row=row, column=0, sticky="nw", **pad)
        self.txt_channels = tk.Text(form, height=4, width=30)
        self.txt_channels.grid(row=row, column=1, columnspan=3, sticky="ew", **pad)

        row += 1
        ttk.Label(form, text="Mensaje para el chat").grid(row=row, column=0, sticky="w", **pad)
        ttk.Entry(form, textvariable=self.var_message).grid(row=row, column=1, columnspan=3, sticky="ew", **pad)

        row += 1
        ttk.Label(form, text="Intervalo (segundos)").grid(row=row, column=0, sticky="w", **pad)
        ttk.Spinbox(form, from_=10, to=3600, increment=10, textvariable=self.var_interval, width=8).grid(
            row=row, column=1, sticky="w", **pad)

        row += 1
        ttk.Label(form, text="Coordenadas del chat").grid(row=row, column=0, sticky="w", **pad)
        coords = ttk.Frame(form)
        coords.grid(row=row, column=1, columnspan=3, sticky="w", **pad)
        ttk.Label(coords, text="X").pack(side="left")
        ttk.Entry(coords, textvariable=self.var_x, width=7).pack(side="left", padx=(3, 10))
        ttk.Label(coords, text="Y").pack(side="left")
        ttk.Entry(coords, textvariable=self.var_y, width=7).pack(side="left", padx=(3, 10))
        self.btn_capture = ttk.Button(coords, text="Capturar coordenadas", command=self._start_capture)
        self.btn_capture.pack(side="left")

        row += 1
        ttk.Checkbutton(form, text="Abrir links de Twitch que lleguen a Discord con @everyone",
                        variable=self.var_links).grid(row=row, column=0, columnspan=4, sticky="w", **pad)
        row += 1
        ttk.Checkbutton(form, text="Reproducir sonido al abrir un stream",
                        variable=self.var_sound).grid(row=row, column=0, columnspan=4, sticky="w", **pad)

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", padx=10, pady=5)
        ttk.Button(buttons, text="Guardar", command=self._save).pack(side="left")
        self.btn_start = ttk.Button(buttons, text="▶ Iniciar", command=self._start_bot)
        self.btn_start.pack(side="left", padx=6)
        self.btn_stop = ttk.Button(buttons, text="■ Detener", command=self._stop_bot, state="disabled")
        self.btn_stop.pack(side="left")
        self.lbl_status = ttk.Label(buttons, text="● Detenido", foreground="gray")
        self.lbl_status.pack(side="right")

        logs = ttk.LabelFrame(self, text="Registro")
        logs.pack(fill="both", expand=True, padx=10, pady=(5, 10))
        self.txt_log = scrolledtext.ScrolledText(logs, height=12, state="disabled", wrap="word")
        self.txt_log.pack(fill="both", expand=True, padx=4, pady=4)

    def _toggle_secrets(self):
        char = "" if self.var_show.get() else "•"
        self.ent_discord.configure(show=char)
        self.ent_secret.configure(show=char)

    # ---------- configuración ----------

    def _load_into_form(self):
        c = self.cfg
        self.var_discord.set(c["discord_token"])
        self.var_client_id.set(c["twitch_client_id"])
        self.var_secret.set(c["twitch_client_secret"])
        self.txt_channels.delete("1.0", "end")
        self.txt_channels.insert("1.0", "\n".join(c["twitch_channels"]))
        self.var_message.set(c["chat_message"])
        self.var_interval.set(str(c["check_interval"]))
        coords = c.get("chat_click_coords") or ["", ""]
        self.var_x.set(str(coords[0]))
        self.var_y.set(str(coords[1]))
        self.var_links.set(bool(c["open_discord_links"]))
        self.var_sound.set(bool(c["play_sound"]))

    def _read_form(self):
        """Lee el formulario y valida. Devuelve el dict o None si hay errores."""
        errors = []
        try:
            interval = int(self.var_interval.get())
            if interval < 10:
                errors.append("El intervalo mínimo es 10 segundos.")
        except ValueError:
            interval = 60
            errors.append("El intervalo debe ser un número entero.")

        x, y = self.var_x.get().strip(), self.var_y.get().strip()
        coords = None
        if x or y:
            try:
                coords = [int(x), int(y)]
            except ValueError:
                errors.append("Las coordenadas deben ser números enteros.")

        channels = []
        for line in self.txt_channels.get("1.0", "end").replace(",", "\n").splitlines():
            name = line.strip().lstrip("@").lower()
            # Acepta también links completos: https://www.twitch.tv/canal
            if "twitch.tv/" in name:
                name = name.split("twitch.tv/", 1)[1].split("/")[0].split("?")[0]
            if name and name not in channels:
                channels.append(name)

        if errors:
            messagebox.showerror("Revisá la configuración", "\n".join(errors), parent=self)
            return None

        return {
            "discord_token": self.var_discord.get().strip(),
            "twitch_client_id": self.var_client_id.get().strip(),
            "twitch_client_secret": self.var_secret.get().strip(),
            "twitch_channels": channels,
            "chat_message": self.var_message.get(),
            "chat_click_coords": coords,
            "check_interval": interval,
            "open_discord_links": self.var_links.get(),
            "play_sound": self.var_sound.get(),
        }

    def _save(self, quiet=False):
        cfg = self._read_form()
        if cfg is None:
            return None
        try:
            path = save_config(cfg)
        except OSError as e:
            messagebox.showerror("No se pudo guardar", str(e), parent=self)
            return None
        self.cfg = cfg
        if not quiet:
            logging.info(f"💾 Configuración guardada en {path}")
        return cfg

    # ---------- captura de coordenadas ----------

    def _start_capture(self):
        self.btn_capture.configure(state="disabled")
        logging.info(f"🖱️ Mové el mouse al campo de chat de Twitch. Capturando en {CAPTURE_SECONDS} s...")
        self._capture_tick(CAPTURE_SECONDS)

    def _capture_tick(self, remaining):
        if remaining > 0:
            self.btn_capture.configure(text=f"Capturando en {remaining}...")
            self.after(1000, self._capture_tick, remaining - 1)
            return
        try:
            import pyautogui
            x, y = pyautogui.position()
        except Exception:  # noqa: BLE001 - sin pyautogui se usa la posición que da Tk
            x, y = self.winfo_pointerxy()
        self.var_x.set(str(x))
        self.var_y.set(str(y))
        self.btn_capture.configure(text="Capturar coordenadas", state="normal")
        logging.info(f"📍 Coordenadas detectadas: x={x}, y={y}  (acordate de Guardar)")

    # ---------- bot ----------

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
        cfg = self._save(quiet=True)
        if cfg is None:
            return
        if not cfg["discord_token"]:
            messagebox.showerror("Falta el token", "Ingresá el token del bot de Discord.", parent=self)
            return
        if not cfg["chat_click_coords"]:
            logging.warning("⚠️ No hay coordenadas del chat: se abrirán los streams pero no se escribirá el mensaje.")
        self.runner = BotRunner(cfg, paste_text=self._paste_text,
                                on_stopped=lambda: self.after(0, self._set_running, False))
        self.runner.start()
        self._set_running(True)
        logging.info("🚀 Iniciando bot...")

    def _stop_bot(self):
        if self.runner:
            logging.info("Deteniendo bot...")
            self.btn_stop.configure(state="disabled")
            self.runner.stop()

    def _set_running(self, running):
        self.btn_start.configure(state="disabled" if running else "normal")
        self.btn_stop.configure(state="normal" if running else "disabled")
        self.lbl_status.configure(text="● En ejecución" if running else "● Detenido",
                                  foreground="green" if running else "gray")

    # ---------- registro ----------

    def _poll_logs(self):
        lines = []
        while True:
            try:
                lines.append(self.log_queue.get_nowait())
            except queue.Empty:
                break
        if lines:
            self.txt_log.configure(state="normal")
            self.txt_log.insert("end", "\n".join(lines) + "\n")
            # Limita el panel a las últimas 1000 líneas.
            excess = int(self.txt_log.index("end-1c").split(".")[0]) - 1000
            if excess > 0:
                self.txt_log.delete("1.0", f"{excess + 1}.0")
            self.txt_log.see("end")
            self.txt_log.configure(state="disabled")
        self.after(200, self._poll_logs)

    def _on_close(self):
        if self.runner and self.runner.running:
            if not messagebox.askyesno("Salir", "El bot está en ejecución. ¿Detenerlo y salir?", parent=self):
                return
            self.runner.stop()
            self.runner.thread.join(timeout=5)
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
