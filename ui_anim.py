"""Animaciones simples para CustomTkinter: transiciones de color, pulsos y deslizamientos."""

import math
import time

import customtkinter as ctk

FRAME_MS = 16  # ~60 fps


def _rgb(hex_color):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(c1, c2, t):
    """Mezcla dos colores hex. t=0 -> c1, t=1 -> c2."""
    a, b = _rgb(c1), _rgb(c2)
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def ease_out(t):
    return 1 - (1 - t) ** 3


class Tween:
    """Anima una propiedad de color de un widget. Un tween nuevo cancela al anterior del mismo widget/propiedad."""

    _running = {}

    @classmethod
    def color(cls, widget, prop, start, end, duration=140, on_done=None):
        key = (str(widget), prop)
        job = cls._running.pop(key, None)
        if job:
            try:
                widget.after_cancel(job)
            except Exception:  # noqa: BLE001
                pass
        t0 = time.perf_counter()

        def step():
            try:
                t = min(1.0, (time.perf_counter() - t0) * 1000 / duration)
                widget.configure(**{prop: mix(start, end, ease_out(t))})
            except Exception:  # noqa: BLE001 - el widget pudo destruirse
                cls._running.pop(key, None)
                return
            if t < 1.0:
                cls._running[key] = widget.after(FRAME_MS, step)
            else:
                cls._running.pop(key, None)
                if on_done:
                    on_done()

        step()


class AnimatedButton(ctk.CTkButton):
    """Botón con transición suave de color al pasar el mouse y un destello al hacer clic."""

    def __init__(self, master, fg_color, hover_color, flash_color=None, **kw):
        kw.pop("hover", None)
        super().__init__(master, fg_color=fg_color, hover=False, **kw)
        self._base = fg_color
        self._hover_c = hover_color
        self._flash = flash_color or mix(hover_color, "#ffffff", 0.25)
        self._current = fg_color
        self._inside = False
        # Ojo: CTkButton ya usa _on_enter/_on_leave/_on_release internamente (el clic llama a
        # command desde _on_release). Por eso estos métodos tienen nombres propios.
        self.bind("<Enter>", self._anim_enter)
        self.bind("<Leave>", self._anim_leave)
        self.bind("<ButtonPress-1>", self._anim_press)

    def _anim_to(self, color, duration=140):
        start = self._current if self._current != "transparent" else self._parent_bg()
        end = color if color != "transparent" else self._parent_bg()
        self._current = color

        def done():
            if color == "transparent":
                self.configure(fg_color="transparent")

        Tween.color(self, "fg_color", start, end, duration, on_done=done)

    def _parent_bg(self):
        try:
            c = self.master.cget("fg_color")
            if isinstance(c, (list, tuple)):
                c = c[1]
            if c == "transparent":
                return self.master.master.cget("fg_color") if hasattr(self.master, "master") else "#0E0E10"
            return c
        except Exception:  # noqa: BLE001
            return "#0E0E10"

    def _enabled(self):
        return self.cget("state") != "disabled"

    def _anim_enter(self, _e=None):
        if not self._inside and self._enabled():
            self._inside = True
            self._anim_to(self._hover_c)

    def _anim_leave(self, _e=None):
        # Pasar del fondo al texto del botón dispara Leave+Enter: se verifica dónde quedó el mouse.
        self.after(15, self._anim_check_leave)

    def _anim_check_leave(self):
        try:
            x, y = self.winfo_pointerxy()
            w = self.winfo_containing(x, y)
        except Exception:  # noqa: BLE001
            w = None
        while w is not None and w is not self:
            w = getattr(w, "master", None)
        if w is None and self._inside:
            self._inside = False
            self._anim_to(self._base, 220)

    def _anim_press(self, _e=None):
        if self._enabled():
            Tween.color(self, "fg_color", self._flash, self._hover_c, 260)
            self._current = self._hover_c

    def set_colors(self, base, hover=None, animate=True):
        """Cambia el color base (por ejemplo al activar/desactivar). Con transición."""
        self._base = base
        if hover:
            self._hover_c = hover
            self._flash = mix(hover, "#ffffff", 0.25)
        target = self._hover_c if (self._inside and self._enabled()) else base
        if animate:
            self._anim_to(target, 200)
        else:
            self._current = target
            self.configure(fg_color=target)


class Pulser:
    """Un solo temporizador que hace 'latir' el color de varios widgets."""

    def __init__(self, root, period_ms=1400):
        self.root = root
        self.period = period_ms / 1000
        self.items = {}
        self._tick()

    def add(self, widget, prop, c1, c2):
        self.items[str(widget)] = (widget, prop, c1, c2)

    def remove(self, widget):
        self.items.pop(str(widget), None)

    def _tick(self):
        t = (math.sin(time.perf_counter() * 2 * math.pi / self.period) + 1) / 2
        for key, (w, prop, c1, c2) in list(self.items.items()):
            try:
                if not w.winfo_exists():
                    raise RuntimeError
                w.configure(**{prop: mix(c1, c2, t)})
            except Exception:  # noqa: BLE001 - widget destruido
                self.items.pop(key, None)
        self.root.after(50, self._tick)


def slide_in(widget, duration=200, offset=40):
    """Muestra un widget con place() deslizándolo desde la derecha."""
    t0 = time.perf_counter()
    cancel_slide(widget)

    def step():
        t = min(1.0, (time.perf_counter() - t0) * 1000 / duration)
        try:
            widget.place(x=round(offset * (1 - ease_out(t))), y=0, relwidth=1, relheight=1)
        except Exception:  # noqa: BLE001
            return
        if t < 1.0:
            widget._slide_job = widget.after(FRAME_MS, step)
        else:
            widget._slide_job = None

    step()


def cancel_slide(widget):
    """Corta un deslizamiento en curso (si no, podría volver a mostrar una página ya oculta)."""
    job = getattr(widget, "_slide_job", None)
    if job:
        try:
            widget.after_cancel(job)
        except Exception:  # noqa: BLE001
            pass
    widget._slide_job = None
