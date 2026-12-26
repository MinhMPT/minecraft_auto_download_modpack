from __future__ import annotations

import math
import time
import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional

from .ui_animations import AnimationEngine, ease_in_out_cubic, ease_out_cubic, ease_out_quart, lerp_color
from .ui_logo import get_stone_logo_photo
from .ui_theme import AccentPreset, FontPalette, ThemeMode, ThemeTokens, get_accent_swatch


def _set_canvas_bg_if_changed(canvas: tk.Canvas, color: str) -> None:
    """Only call Canvas.configure(bg=...) when changed to avoid Tk default-size resets."""
    if canvas.cget("bg") != color:
        tk.Canvas.configure(canvas, bg=color)


def _rounded_rect_points(x1: float, y1: float, x2: float, y2: float, r: float, segs: int = 4) -> list[float]:
    """Compute crisp quarter-circle arc points for a fast non-Bezier rounded rectangle."""
    max_r = max(0.0, min((x2 - x1) / 2.0, (y2 - y1) / 2.0))
    rad = min(max(0.0, r), max_r)
    pts: list[float] = []
    # Clockwise from top-right corner
    corners = (
        (x2 - rad, y1 + rad, -math.pi * 0.5, 0.0),
        (x2 - rad, y2 - rad, 0.0, math.pi * 0.5),
        (x1 + rad, y2 - rad, math.pi * 0.5, math.pi),
        (x1 + rad, y1 + rad, math.pi, math.pi * 1.5),
    )
    step = (math.pi * 0.5) / segs
    for cx, cy, a0, _a1 in corners:
        for i in range(segs + 1):
            a = a0 + step * i
            pts.append(cx + rad * math.cos(a))
            pts.append(cy + rad * math.sin(a))
    return pts


def draw_rounded_rect(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    r: float,
    **kwargs,
) -> int:
    """Draw a fast, crisp rounded rectangle on a Canvas without expensive Bezier splines."""
    max_r = max(0.0, min((x2 - x1) / 2.0, (y2 - y1) / 2.0))
    rad = min(max(0.0, r), max_r)
    if rad <= 0.5:
        return canvas.create_rectangle(x1, y1, x2, y2, **kwargs)
    return canvas.create_polygon(_rounded_rect_points(x1, y1, x2, y2, rad), smooth=False, **kwargs)


class FluentIcons:
    """Segoe Fluent Icons / MDL2 Assets codepoints with monochrome Unicode fallbacks."""

    _GLYPHS: dict[str, tuple[str, str]] = {
        "home": ("\uE80F", "\u2302"),
        "mods": ("\uE8FD", "\u2630"),
        "settings": ("\uE713", "\u2699"),
        "loader": ("\uE7FC", "\u25C8"),
        "logs": ("\uE756", "\u25A4"),
        "appearance": ("\uE771", "\u25D0"),
        "sun": ("\uE706", "\u2600"),
        "moon": ("\uE708", "\u263D"),
        "folder": ("\uE8B7", "\u25A1"),
        "file": ("\uE8A5", "\u25AF"),
        "search": ("\uE721", "\u2315"),
        "download": ("\uE896", "\u2193"),
        "play": ("\uE768", "\u25B6"),
        "stop": ("\uE71A", "\u25A0"),
        "export": ("\uEDE1", "\u2197"),
        "server": ("\uE977", "\u25A3"),
        "check": ("\uE73E", "\u2713"),
        "warning": ("\uE7BA", "\u25B3"),
        "error": ("\uEA39", "\u00D7"),
        "info": ("\uE946", "\u24D8"),
        "chevron_down": ("\uE70D", "\u2304"),
        "chevron_right": ("\uE76C", "\u203A"),
        "eye": ("\uE7B3", "\u25C9"),
        "eye_off": ("\uED1A", "\u25CE"),
        "copy": ("\uE8C8", "\u2398"),
        "trash": ("\uE74D", "\u232B"),
        "external": ("\uE8A7", "\u2197"),
        "sliders": ("\uE9E9", "\u2261"),
        "key": ("\uE8D7", "\u25C6"),
        "sparkles": ("\uE734", "\u2726"),
        "refresh": ("\uE72C", "\u21BB"),
        "plus": ("\uE710", "+"),
        "minus": ("\uE738", "\u2212"),
        "close": ("\uE711", "\u00D7"),
        "ram": ("\uE964", "\u25AB"),
        "package": ("\uE7B8", "\u25A2"),
        "cube": ("\uF158", "\u2B21"),
        "shader": ("\uE790", "\u25C7"),
        "resource": ("\uEB9F", "\u25A6"),
        "datapack": ("\uE8F1", "\u25EB"),
        "override": ("\uE8B7", "\u25A4"),
        "shield": ("\uEA18", "\u25C6"),
        "system": ("\uE7F4", "\u25D1"),
        "speed": ("\uEC4A", "\u25B2"),
        "rocket": ("\uE7AD", "\u25B8"),
    }

    @classmethod
    def get(cls, name: str, fonts: FontPalette) -> str:
        pair = cls._GLYPHS.get(name)
        if not pair:
            return ""
        return pair[0] if fonts.icon else pair[1]

    @classmethod
    def font(cls, fonts: FontPalette, size: int = 12) -> tuple:
        if fonts.icon:
            return (fonts.icon, size)
        return (fonts.text, size)


def draw_app_emblem(canvas: tk.Canvas, cx: float, cy: float, size: float, tokens: ThemeTokens) -> None:
    """Render the original minimal stone-block logo inside a rounded Fluent badge."""
    badge_bg = tokens.bg_card_hover if tokens.is_dark else tokens.bg_card_secondary
    photo = get_stone_logo_photo(
        canvas,
        size=max(24, int(round(size))),
        with_badge=True,
        badge_bg_hex=badge_bg,
        badge_border_hex=tokens.border_card,
    )
    canvas._emblem_photo = photo  # Prevent Tkinter garbage collection
    canvas.create_image(cx, cy, image=photo, anchor="center")


class FluentButton(tk.Canvas):
    """Windows 11 Fluent rounded button with animated hover/press and focus ring."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        command: Optional[Callable[[], None]],
        tokens: ThemeTokens,
        fonts: FontPalette,
        anim: AnimationEngine,
        variant: str = "standard",
        icon: Optional[str] = None,
        width: Optional[int] = None,
        height: int = 34,
        padx: int = 14,
        state: str = tk.NORMAL,
    ) -> None:
        self._text = text
        self._command = command
        self._tokens = tokens
        self._fonts = fonts
        self._anim = anim
        self._variant = variant
        self._icon = icon
        self._fixed_width = width
        self._btn_height = height
        self._padx = padx
        self._disabled = state == tk.DISABLED
        self._hovered = False
        self._pressed = False
        self._focused = False

        bg, border, fg, bottom = self._target_colors()
        self._cur_bg = bg
        self._cur_border = border
        self._cur_fg = fg
        self._cur_bottom = bottom
        self._bg_item: Optional[int] = None
        self._bottom_item: Optional[int] = None
        self._icon_item: Optional[int] = None
        self._text_item: Optional[int] = None
        self._last_size: tuple[int, int] = (0, 0)

        self._anim_key = f"btn_{id(self)}"
        calc_w = self._compute_width()

        super().__init__(
            parent,
            width=calc_w,
            height=height,
            bg=self._parent_bg(parent),
            highlightthickness=0,
            bd=0,
            takefocus=1 if not self._disabled else 0,
            cursor="arrow" if self._disabled else "hand2",
        )
        self.bind("<Configure>", self._on_configure)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<FocusIn>", self._on_focus_in)
        self.bind("<FocusOut>", self._on_focus_out)
        self.bind("<Return>", self._on_key_activate)
        self.bind("<space>", self._on_key_activate)

    def _on_configure(self, e) -> None:
        sz = (e.width, e.height)
        if sz == self._last_size or e.width <= 2 or e.height <= 2:
            return
        self._last_size = sz
        self._redraw()

    def _parent_bg(self, parent: tk.Misc) -> str:
        try:
            return parent.cget("bg")
        except Exception:
            return self._tokens.bg_card

    def _compute_width(self) -> int:
        if self._fixed_width is not None:
            return self._fixed_width
        est = self._padx * 2
        if self._icon:
            est += 20 if self._text else 12
        est += int(len(self._text) * 7.6) + (6 if self._text else 0)
        return max(34, est)

    def _target_colors(self) -> tuple[str, str, str, str]:
        t = self._tokens
        if self._disabled:
            if self._variant == "subtle":
                return (self._parent_bg(self.master) if hasattr(self, "master") and self.master else t.bg_card,
                        "", t.text_disabled, "")
            return (t.bg_card_secondary, t.border_card, t.text_disabled, t.border_card)

        if self._variant == "accent":
            if self._pressed:
                return (t.accent_press, t.accent_press, t.text_on_accent, t.accent_press)
            if self._hovered:
                return (t.accent_hover, t.accent_hover, t.text_on_accent, t.accent_press)
            return (t.accent, t.accent, t.text_on_accent, t.accent_press)

        if self._variant == "danger":
            if self._pressed:
                return (t.danger_bg, t.danger_fg, t.danger_fg, t.danger_fg)
            if self._hovered:
                return (t.danger_bg, t.danger_fg, t.danger_fg, t.danger_fg)
            return (t.bg_control, t.border_control, t.danger_fg, t.border_control_bottom)

        if self._variant == "subtle":
            parent_bg = self._parent_bg(self.master) if hasattr(self, "master") and self.master else t.bg_card
            if self._pressed:
                return (t.bg_nav_active, t.border_card, t.text_primary, t.border_card)
            if self._hovered:
                return (t.bg_nav_hover, t.border_card, t.text_primary, t.border_card)
            return (parent_bg, parent_bg, t.text_primary, parent_bg)

        # standard
        if self._pressed:
            return (t.bg_control_press, t.border_control, t.text_primary, t.border_control)
        if self._hovered:
            return (t.bg_control_hover, t.border_control, t.text_primary, t.border_control_bottom)
        return (t.bg_control, t.border_control, t.text_primary, t.border_control_bottom)

    def _transition_to_target(self, duration_ms: int) -> None:
        start_bg, start_b, start_fg, start_bot = self._cur_bg, self._cur_border, self._cur_fg, self._cur_bottom
        tgt_bg, tgt_b, tgt_fg, tgt_bot = self._target_colors()
        if not tgt_b:
            tgt_b = tgt_bg
        if not start_b:
            start_b = start_bg
        if not tgt_bot:
            tgt_bot = tgt_b
        if not start_bot:
            start_bot = start_b

        def _step(p: float) -> None:
            self._cur_bg = lerp_color(start_bg, tgt_bg, p)
            self._cur_border = lerp_color(start_b, tgt_b, p)
            self._cur_fg = lerp_color(start_fg, tgt_fg, p)
            self._cur_bottom = lerp_color(start_bot, tgt_bot, p)
            self._update_colors()

        self._anim.animate(self._anim_key, duration_ms, _step, easing=ease_out_quart)

    def _update_colors(self) -> None:
        if self._bg_item is None:
            self._redraw()
            return
        outline_col = self._cur_border if self._variant != "subtle" or self._hovered or self._pressed else self._cur_bg
        try:
            self.itemconfigure(self._bg_item, fill=self._cur_bg, outline=outline_col)
            if self._bottom_item is not None:
                show_bottom = self._variant in ("standard", "danger") and not self._disabled and not self._pressed
                self.itemconfigure(
                    self._bottom_item,
                    fill=self._cur_bottom,
                    state="normal" if show_bottom else "hidden",
                )
            if self._icon_item is not None:
                self.itemconfigure(self._icon_item, fill=self._cur_fg)
            if self._text_item is not None:
                self.itemconfigure(self._text_item, fill=self._cur_fg)
        except tk.TclError:
            self._redraw()

    def _redraw(self) -> None:
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2 or h <= 2:
            return
        self.delete("all")
        self._bg_item = None
        self._bottom_item = None
        self._icon_item = None
        self._text_item = None
        bg_outer = self._parent_bg(self.master)
        _set_canvas_bg_if_changed(self, bg_outer)

        pad = 2 if self._focused else 1
        x1, y1, x2, y2 = pad, pad, w - pad - 1, h - pad - 1

        if self._focused and not self._disabled:
            draw_rounded_rect(self, 0, 0, w - 1, h - 1, r=6, fill="", outline=self._tokens.accent, width=2)

        outline_col = self._cur_border if self._variant != "subtle" or self._hovered or self._pressed else self._cur_bg
        self._bg_item = draw_rounded_rect(self, x1, y1, x2, y2, r=5, fill=self._cur_bg, outline=outline_col, width=1)

        if self._variant in ("standard", "danger"):
            show_bottom = not self._disabled and not self._pressed
            self._bottom_item = self.create_line(
                x1 + 4,
                y2,
                x2 - 4,
                y2,
                fill=self._cur_bottom,
                width=1,
                state="normal" if show_bottom else "hidden",
            )

        # Render icon + text centered
        cx = w / 2.0
        cy = h / 2.0
        if self._icon and self._text:
            glyph = FluentIcons.get(self._icon, self._fonts)
            icon_font = FluentIcons.font(self._fonts, 11)
            text_font = self._fonts.spec("semibold" if self._variant == "accent" else "text", 9)
            t_id = self.create_text(0, cy, text=self._text, font=text_font, fill=self._cur_fg, anchor="w")
            i_id = self.create_text(0, cy, text=glyph, font=icon_font, fill=self._cur_fg, anchor="w")
            tb = self.bbox(t_id)
            ib = self.bbox(i_id)
            tw = (tb[2] - tb[0]) if tb else 0
            iw = (ib[2] - ib[0]) if ib else 0
            gap = 7
            total_w = iw + gap + tw
            start_x = cx - total_w / 2.0
            self.coords(i_id, start_x, cy)
            self.coords(t_id, start_x + iw + gap, cy)
            self._icon_item = i_id
            self._text_item = t_id
        elif self._icon:
            glyph = FluentIcons.get(self._icon, self._fonts)
            self._icon_item = self.create_text(cx, cy, text=glyph, font=FluentIcons.font(self._fonts, 11), fill=self._cur_fg)
        else:
            text_font = self._fonts.spec("semibold" if self._variant == "accent" else "text", 9)
            self._text_item = self.create_text(cx, cy, text=self._text, font=text_font, fill=self._cur_fg)

    def _on_enter(self, _e) -> None:
        if not self._disabled:
            self._hovered = True
            self._transition_to_target(120)

    def _on_leave(self, _e) -> None:
        self._hovered = False
        self._pressed = False
        self._transition_to_target(140)

    def _on_press(self, _e) -> None:
        if not self._disabled:
            self._pressed = True
            self._transition_to_target(70)

    def _on_release(self, e) -> None:
        if self._disabled:
            return
        was_pressed = self._pressed
        self._pressed = False
        inside = 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height()
        self._hovered = inside
        self._transition_to_target(120)
        if was_pressed and inside and self._command:
            self._command()

    def _on_focus_in(self, _e) -> None:
        if not self._disabled:
            self._focused = True
            self._redraw()

    def _on_focus_out(self, _e) -> None:
        self._focused = False
        self._redraw()

    def _on_key_activate(self, _e) -> None:
        if not self._disabled and self._command:
            self._command()

    def set_text(self, text: str) -> None:
        self._text = text
        if self._fixed_width is None:
            super().configure(width=self._compute_width())
        self._redraw()

    def set_icon(self, icon: Optional[str]) -> None:
        self._icon = icon
        self._redraw()

    def set_disabled(self, disabled: bool) -> None:
        self._disabled = disabled
        if disabled:
            self._hovered = False
            self._pressed = False
            self._focused = False
        super().configure(
            cursor="arrow" if disabled else "hand2",
            takefocus=0 if disabled else 1,
        )
        bg, border, fg, bottom = self._target_colors()
        self._cur_bg, self._cur_border, self._cur_fg, self._cur_bottom = bg, border, fg, bottom
        self._redraw()

    def configure(self, cnf=None, **kw):
        if "state" in kw:
            self.set_disabled(kw.pop("state") == tk.DISABLED)
        if "text" in kw:
            self.set_text(kw.pop("text"))
        if kw or cnf:
            return super().configure(cnf, **kw)
        return None

    config = configure

    def apply_theme(self, tokens: ThemeTokens, fonts: FontPalette) -> None:
        self._tokens = tokens
        self._fonts = fonts
        bg, border, fg, bottom = self._target_colors()
        self._cur_bg, self._cur_border, self._cur_fg, self._cur_bottom = bg, border, fg, bottom
        self._redraw()


class FluentToggleSwitch(tk.Canvas):
    """Authentic Windows 11 ToggleSwitch with smooth pill & thumb animation."""

    def __init__(
        self,
        parent: tk.Misc,
        variable: tk.BooleanVar,
        tokens: ThemeTokens,
        fonts: FontPalette,
        anim: AnimationEngine,
        show_label: bool = True,
        on_change: Optional[Callable[[bool], None]] = None,
    ) -> None:
        self._var = variable
        self._tokens = tokens
        self._fonts = fonts
        self._anim = anim
        self._show_label = show_label
        self._on_change = on_change
        self._hovered = False
        self._pressed = False
        self._focused = False
        self._anim_key = f"tgl_{id(self)}"

        val = bool(self._var.get())
        self._progress = 1.0 if val else 0.0
        self._stretch = 0.0
        self._track_item: Optional[int] = None
        self._thumb_item: Optional[int] = None
        self._label_item: Optional[int] = None
        self._focus_item: Optional[int] = None
        self._last_size: tuple[int, int] = (0, 0)

        width = 82 if show_label else 48
        height = 28

        super().__init__(
            parent,
            width=width,
            height=height,
            bg=self._parent_bg(parent),
            highlightthickness=0,
            bd=0,
            takefocus=1,
            cursor="hand2",
        )

        self._var_trace = self._var.trace_add("write", lambda *_: self._sync_from_var())
        self.bind("<Destroy>", self._on_destroy)
        self.bind("<Configure>", self._on_configure)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.bind("<FocusOut>", lambda _e: self._set_focus(False))
        self.bind("<space>", self._on_key_toggle)
        self.bind("<Return>", self._on_key_toggle)

    def _on_configure(self, e) -> None:
        sz = (e.width, e.height)
        if sz == self._last_size or e.width <= 2 or e.height <= 2:
            return
        self._last_size = sz
        self._redraw()

    def _parent_bg(self, parent: tk.Misc) -> str:
        try:
            return parent.cget("bg")
        except Exception:
            return self._tokens.bg_card

    def _on_destroy(self, e) -> None:
        if e.widget is self:
            try:
                self._var.trace_remove("write", self._var_trace)
            except Exception:
                pass

    def _set_focus(self, focused: bool) -> None:
        self._focused = focused
        self._redraw()

    def _sync_from_var(self) -> None:
        target = 1.0 if self._var.get() else 0.0
        start = self._progress

        def _step(p: float) -> None:
            self._progress = start + (target - start) * p
            self._update_visuals()

        self._anim.animate(self._anim_key, 170, _step, easing=ease_out_quart)

    def _toggle(self) -> None:
        new_val = not bool(self._var.get())
        self._var.set(new_val)
        if self._on_change:
            self._on_change(new_val)

    def _on_enter(self, _e) -> None:
        self._hovered = True
        self._update_visuals()

    def _on_leave(self, _e) -> None:
        self._hovered = False
        self._pressed = False
        self._animate_stretch(0.0)

    def _on_press(self, _e) -> None:
        self._pressed = True
        self._animate_stretch(1.0)

    def _on_release(self, e) -> None:
        was_pressed = self._pressed
        self._pressed = False
        self._animate_stretch(0.0)
        if was_pressed and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self._toggle()

    def _on_key_toggle(self, _e) -> None:
        self._toggle()

    def _animate_stretch(self, target: float) -> None:
        start = self._stretch

        def _step(p: float) -> None:
            self._stretch = start + (target - start) * p
            self._update_visuals()

        self._anim.animate(f"{self._anim_key}_st", 90, _step, easing=ease_out_quart)

    def _geometry(self, w: int, h: int) -> tuple[float, float, float, float, float, float, float]:
        track_w, track_h = 42.0, 22.0
        tx1 = (w - track_w - 2.0) if self._show_label else (w - track_w) / 2.0
        ty1 = (h - track_h) / 2.0
        tx2 = tx1 + track_w
        ty2 = ty1 + track_h
        base_d = 12.0 + (2.0 if self._hovered and not self._pressed else 0.0)
        thumb_w = base_d + 3.0 * self._stretch
        thumb_h = base_d
        margin = (track_h - thumb_h) / 2.0
        min_x = tx1 + margin
        max_x = tx2 - margin - thumb_w
        bx1 = min_x + (max_x - min_x) * self._progress
        by1 = ty1 + margin
        return tx1, ty1, tx2, ty2, bx1, by1, thumb_w

    def _update_visuals(self) -> None:
        if self._track_item is None or self._thumb_item is None:
            self._redraw()
            return
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2 or h <= 2:
            return
        t = self._tokens
        tx1, ty1, tx2, ty2, bx1, by1, thumb_w = self._geometry(w, h)
        thumb_h = (ty2 - ty1) - 2.0 * (by1 - ty1)
        off_bg = t.bg_control_hover if self._hovered else t.toggle_off_bg
        on_bg = t.accent_hover if self._hovered else t.accent
        track_fill = lerp_color(off_bg, on_bg, self._progress)
        track_border = lerp_color(t.toggle_off_border, on_bg, self._progress)
        thumb_color = lerp_color(t.toggle_off_thumb, t.text_on_accent, self._progress)
        try:
            if self._focus_item is not None:
                self.itemconfigure(
                    self._focus_item,
                    outline=t.accent,
                    state="normal" if self._focused else "hidden",
                )
            self.itemconfigure(self._track_item, fill=track_fill, outline=track_border)
            self.coords(self._thumb_item, *_rounded_rect_points(bx1, by1, bx1 + thumb_w, by1 + thumb_h, thumb_h / 2.0))
            self.itemconfigure(self._thumb_item, fill=thumb_color)
            if self._label_item is not None:
                lbl = "Bật" if self._progress >= 0.5 else "Tắt"
                self.itemconfigure(
                    self._label_item,
                    text=lbl,
                    fill=t.text_primary if self._progress >= 0.5 else t.text_secondary,
                )
        except tk.TclError:
            self._redraw()

    def _redraw(self) -> None:
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2 or h <= 2:
            return
        self.delete("all")
        _set_canvas_bg_if_changed(self, self._parent_bg(self.master))

        t = self._tokens
        tx1, ty1, tx2, ty2, bx1, by1, thumb_w = self._geometry(w, h)
        thumb_h = (ty2 - ty1) - 2.0 * (by1 - ty1)

        self._focus_item = draw_rounded_rect(
            self,
            tx1 - 2,
            ty1 - 2,
            tx2 + 2,
            ty2 + 2,
            r=13,
            fill="",
            outline=t.accent,
            width=2,
            state="normal" if self._focused else "hidden",
        )

        off_bg = t.bg_control_hover if self._hovered else t.toggle_off_bg
        on_bg = t.accent_hover if self._hovered else t.accent
        track_fill = lerp_color(off_bg, on_bg, self._progress)
        track_border = lerp_color(t.toggle_off_border, on_bg, self._progress)

        self._track_item = draw_rounded_rect(
            self, tx1, ty1, tx2, ty2, r=(ty2 - ty1) / 2.0, fill=track_fill, outline=track_border, width=1
        )

        thumb_color = lerp_color(t.toggle_off_thumb, t.text_on_accent, self._progress)
        self._thumb_item = draw_rounded_rect(
            self, bx1, by1, bx1 + thumb_w, by1 + thumb_h, r=thumb_h / 2.0, fill=thumb_color, outline=""
        )

        self._label_item = None
        if self._show_label:
            lbl = "Bật" if self._progress >= 0.5 else "Tắt"
            self._label_item = self.create_text(
                tx1 - 10,
                h / 2.0,
                text=lbl,
                font=self._fonts.spec("text", 9),
                fill=t.text_primary if self._progress >= 0.5 else t.text_secondary,
                anchor="e",
            )

    def apply_theme(self, tokens: ThemeTokens, fonts: FontPalette) -> None:
        self._tokens = tokens
        self._fonts = fonts
        self._redraw()


class FluentEntry(tk.Canvas):
    """Windows 11 rounded text input with accent focus bottom bar, placeholder, and eye toggle."""

    def __init__(
        self,
        parent: tk.Misc,
        variable: tk.StringVar,
        tokens: ThemeTokens,
        fonts: FontPalette,
        placeholder: str = "",
        icon: Optional[str] = None,
        password: bool = False,
        height: int = 34,
        width: int = 200,
    ) -> None:
        self._var = variable
        self._tokens = tokens
        self._fonts = fonts
        self._placeholder = placeholder
        self._icon = icon
        self._is_password = password
        self._show_secret = False
        self._focused = False
        self._bg_item: Optional[int] = None
        self._line_item: Optional[int] = None
        self._icon_item: Optional[int] = None
        self._eye_item: Optional[int] = None
        self._placeholder_item: Optional[int] = None
        self._last_size: tuple[int, int] = (0, 0)

        super().__init__(
            parent,
            width=width,
            height=height,
            bg=self._parent_bg(parent),
            highlightthickness=0,
            bd=0,
        )

        self.entry = tk.Entry(
            self,
            textvariable=self._var,
            bd=0,
            highlightthickness=0,
            relief="flat",
            show="\u2022" if password else "",
            font=fonts.spec("text", 9),
            bg=tokens.bg_input,
            fg=tokens.text_primary,
            insertbackground=tokens.text_primary,
            selectbackground=tokens.accent,
            selectforeground=tokens.text_on_accent,
        )
        self._entry_win = self.create_window(10, height / 2.0, window=self.entry, anchor="w")

        self.entry.bind("<FocusIn>", self._on_focus_in)
        self.entry.bind("<FocusOut>", self._on_focus_out)
        self._var_trace = self._var.trace_add("write", lambda *_: self._update_placeholder())
        self.bind("<Destroy>", self._on_destroy)
        self.bind("<Configure>", self._on_configure)
        self.bind("<Button-1>", self._on_canvas_click)

        self._update_placeholder()

    def _on_configure(self, e) -> None:
        sz = (e.width, e.height)
        if sz == self._last_size or e.width <= 6 or e.height <= 6:
            return
        self._last_size = sz
        if self._bg_item is not None and self._line_item is not None:
            self._resize_items(e.width, e.height)
        else:
            self._layout_and_draw()

    def _resize_items(self, w: int, h: int) -> None:
        """Fast in-place resize of retained FluentEntry items without recreating chrome."""
        try:
            self.coords(self._bg_item, *_rounded_rect_points(1, 1, w - 2, h - 2, 5))
            if self._focused:
                self.coords(self._line_item, 4, h - 2, w - 5, h - 2)
            else:
                self.coords(self._line_item, 5, h - 2, w - 6, h - 2)
            left_pad = 34 if self._icon else 12
            if self._icon_item is not None:
                self.coords(self._icon_item, 14, h / 2.0)
            right_pad = 34 if self._is_password else 12
            if self._eye_item is not None:
                self.coords(self._eye_item, w - 18, h / 2.0)
            entry_w = max(20, w - left_pad - right_pad)
            self.coords(self._entry_win, left_pad, h / 2.0)
            self.itemconfigure(self._entry_win, width=entry_w)
            if self._placeholder_item is not None:
                self.coords(self._placeholder_item, 32 if self._icon else 12, h / 2.0)
        except tk.TclError:
            self._layout_and_draw()

    def _parent_bg(self, parent: tk.Misc) -> str:
        try:
            return parent.cget("bg")
        except Exception:
            return self._tokens.bg_card

    def _on_destroy(self, e) -> None:
        if e.widget is self:
            try:
                self._var.trace_remove("write", self._var_trace)
            except Exception:
                pass

    def _on_focus_in(self, _e) -> None:
        self._focused = True
        self._layout_and_draw()

    def _on_focus_out(self, _e) -> None:
        self._focused = False
        self._layout_and_draw()

    def _on_canvas_click(self, e) -> None:
        w = self.winfo_width()
        if self._is_password and e.x >= w - 34:
            self._show_secret = not self._show_secret
            self.entry.configure(show="" if self._show_secret else "\u2022")
            self._layout_and_draw()
            return
        self.entry.focus_set()

    def _update_placeholder(self) -> None:
        try:
            self.delete("placeholder")
            self._placeholder_item = None
            if self._placeholder and not self._var.get() and not self._focused:
                h = self.winfo_height()
                if h > 2:
                    left_pad = 32 if self._icon else 12
                    self._placeholder_item = self.create_text(
                        left_pad,
                        h / 2.0,
                        text=self._placeholder,
                        font=self._fonts.spec("text", 9),
                        fill=self._tokens.text_secondary,
                        anchor="w",
                        tags="placeholder",
                    )
        except tk.TclError:
            pass

    def _layout_and_draw(self) -> None:
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 6 or h <= 6:
            return
        self._last_size = (w, h)
        self.delete("chrome")
        self._bg_item = None
        self._line_item = None
        self._icon_item = None
        self._eye_item = None
        t = self._tokens
        _set_canvas_bg_if_changed(self, self._parent_bg(self.master))

        fill = t.bg_input_focus if self._focused else t.bg_input
        self._bg_item = draw_rounded_rect(
            self, 1, 1, w - 2, h - 2, r=5, fill=fill, outline=t.border_control, width=1, tags="chrome"
        )
        self.tag_lower("chrome")

        # Bottom emphasis line (2px accent when focused, 1px subtle otherwise)
        if self._focused:
            self._line_item = self.create_line(4, h - 2, w - 5, h - 2, fill=t.accent, width=2, tags="chrome")
        else:
            self._line_item = self.create_line(
                5, h - 2, w - 6, h - 2, fill=t.border_control_bottom, width=1, tags="chrome"
            )

        left_pad = 12
        if self._icon:
            self._icon_item = self.create_text(
                14,
                h / 2.0,
                text=FluentIcons.get(self._icon, self._fonts),
                font=FluentIcons.font(self._fonts, 10),
                fill=t.text_secondary,
                anchor="w",
                tags="chrome",
            )
            left_pad = 34

        right_pad = 12
        if self._is_password:
            glyph_key = "eye_off" if self._show_secret else "eye"
            self._eye_item = self.create_text(
                w - 18,
                h / 2.0,
                text=FluentIcons.get(glyph_key, self._fonts),
                font=FluentIcons.font(self._fonts, 10),
                fill=t.accent if self._show_secret else t.text_secondary,
                anchor="center",
                tags="chrome",
            )
            right_pad = 34

        entry_w = max(20, w - left_pad - right_pad)
        self.coords(self._entry_win, left_pad, h / 2.0)
        self.itemconfigure(self._entry_win, width=entry_w)
        self.entry.configure(
            bg=fill,
            fg=t.text_primary,
            insertbackground=t.text_primary,
            selectbackground=t.accent,
            selectforeground=t.text_on_accent,
            font=self._fonts.spec("text", 9),
        )
        self._update_placeholder()

    def apply_theme(self, tokens: ThemeTokens, fonts: FontPalette) -> None:
        self._tokens = tokens
        self._fonts = fonts
        self._layout_and_draw()


class FluentStepper(tk.Frame):
    """Windows 11 NumberBox-style stepper for integer settings."""

    def __init__(
        self,
        parent: tk.Misc,
        variable: tk.IntVar,
        tokens: ThemeTokens,
        fonts: FontPalette,
        anim: AnimationEngine,
        min_val: int = 1,
        max_val: int = 12,
    ) -> None:
        super().__init__(parent, bg=tokens.bg_card_secondary)
        self._var = variable
        self._min = min_val
        self._max = max_val
        self._tokens = tokens
        self._fonts = fonts

        self.btn_dec = FluentButton(
            self, "", self._dec, tokens, fonts, anim, variant="standard", icon="minus", width=32, height=30, padx=0
        )
        self.btn_dec.pack(side=tk.LEFT)

        self.val_label = tk.Label(
            self,
            textvariable=self._var,
            width=4,
            font=fonts.spec("semibold", 10),
            bg=tokens.bg_input,
            fg=tokens.text_primary,
            relief="flat",
            bd=0,
        )
        self.val_label.pack(side=tk.LEFT, fill=tk.Y, padx=4, ipady=2)

        self.btn_inc = FluentButton(
            self, "", self._inc, tokens, fonts, anim, variant="standard", icon="plus", width=32, height=30, padx=0
        )
        self.btn_inc.pack(side=tk.LEFT)

    def _dec(self) -> None:
        cur = int(self._var.get())
        if cur > self._min:
            self._var.set(cur - 1)

    def _inc(self) -> None:
        cur = int(self._var.get())
        if cur < self._max:
            self._var.set(cur + 1)

    def apply_theme(self, tokens: ThemeTokens, fonts: FontPalette) -> None:
        self._tokens = tokens
        self._fonts = fonts
        parent_bg = self.master.cget("bg") if self.master else tokens.bg_card_secondary
        super().configure(bg=parent_bg)
        self.val_label.configure(bg=tokens.bg_input, fg=tokens.text_primary, font=fonts.spec("semibold", 10))
        self.btn_dec.apply_theme(tokens, fonts)
        self.btn_inc.apply_theme(tokens, fonts)


class FluentCard(tk.Canvas):
    """Windows 11 Settings rounded elevated card container."""

    def __init__(
        self,
        parent: tk.Misc,
        tokens: ThemeTokens,
        anim: Optional[AnimationEngine] = None,
        radius: int = 8,
        pad_x: int = 16,
        pad_y: int = 12,
        surface: str = "card",
        interactive: bool = False,
        command: Optional[Callable[[], None]] = None,
    ) -> None:
        self._tokens = tokens
        self._anim = anim
        self._radius = radius
        self._pad_x = pad_x
        self._pad_y = pad_y
        self._surface = surface
        self._interactive = interactive
        self._command = command
        self._cur_fill = self._target_fill(False)
        self._hovered = False
        self._bg_item: Optional[int] = None
        self._last_size: tuple[int, int] = (0, 0)
        self._anim_key = f"card_{id(self)}"

        super().__init__(
            parent,
            width=1,
            height=1,
            bg=self._parent_bg(parent),
            highlightthickness=0,
            bd=0,
            cursor="hand2" if interactive else "arrow",
        )
        self.body = tk.Frame(self, bg=self._cur_fill)
        self.body.pack(fill=tk.BOTH, expand=True, padx=pad_x, pady=pad_y)

        self.bind("<Configure>", self._on_configure)
        if interactive:
            for target in (self, self.body):
                target.bind("<Enter>", self._on_enter)
                target.bind("<Leave>", self._on_leave)
                target.bind("<ButtonRelease-1>", self._on_click)

    def _parent_bg(self, parent: tk.Misc) -> str:
        try:
            return parent.cget("bg")
        except Exception:
            return self._tokens.bg_content

    def _target_fill(self, hovered: bool) -> str:
        if self._surface == "secondary":
            return self._tokens.bg_card_hover if hovered else self._tokens.bg_card_secondary
        return self._tokens.bg_card_hover if hovered else self._tokens.bg_card

    def _on_configure(self, e) -> None:
        sz = (e.width, e.height)
        if sz == self._last_size or e.width <= 2 or e.height <= 2:
            return
        self._last_size = sz
        if self._bg_item is not None:
            try:
                self.coords(self._bg_item, *_rounded_rect_points(1, 1, e.width - 2, e.height - 2, self._radius))
                return
            except tk.TclError:
                pass
        self._redraw()

    def _redraw(self) -> None:
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2 or h <= 2:
            return
        self._last_size = (w, h)
        self.delete("card_bg")
        self._bg_item = draw_rounded_rect(
            self,
            1,
            1,
            w - 2,
            h - 2,
            r=self._radius,
            fill=self._cur_fill,
            outline=self._tokens.border_card,
            width=1,
            tags="card_bg",
        )
        self.tag_lower("card_bg")

    def _set_fill_deep(self, widget: tk.Misc, fill: str) -> None:
        if isinstance(widget, (tk.Frame, tk.Label)):
            try:
                widget.configure(bg=fill)
            except tk.TclError:
                pass
        for child in widget.winfo_children():
            if not isinstance(child, (FluentCard, FluentButton, FluentToggleSwitch, FluentEntry, FluentBadge)):
                self._set_fill_deep(child, fill)

    def _is_pointer_inside(self) -> bool:
        try:
            px, py = self.winfo_pointerxy()
            rx, ry = self.winfo_rootx(), self.winfo_rooty()
            rw, rh = self.winfo_width(), self.winfo_height()
            return rx <= px < rx + rw and ry <= py < ry + rh
        except tk.TclError:
            return False

    def _on_enter(self, _e) -> None:
        if not self._interactive or self._hovered:
            return
        self._hovered = True
        start = self._cur_fill
        end = self._target_fill(True)
        if self._anim:
            self._anim.animate(self._anim_key, 100, lambda p: self._apply_hover_color(lerp_color(start, end, p)))
        else:
            self._apply_hover_color(end)

    def _on_leave(self, _e) -> None:
        if not self._interactive or not self._hovered:
            return
        if _e is not None and self._is_pointer_inside():
            return
        self._hovered = False
        start = self._cur_fill
        end = self._target_fill(False)
        if self._anim:
            self._anim.animate(self._anim_key, 120, lambda p: self._apply_hover_color(lerp_color(start, end, p)))
        else:
            self._apply_hover_color(end)

    def _apply_hover_color(self, color: str) -> None:
        self._cur_fill = color
        self._set_fill_deep(self.body, color)
        if self._bg_item is not None:
            try:
                self.itemconfigure(self._bg_item, fill=color)
            except tk.TclError:
                self._redraw()
        else:
            self._redraw()

    def _on_click(self, _e) -> None:
        if self._command:
            self._command()

    def bind_click_recursive(self, widget: tk.Misc) -> None:
        """Allow clicks on interior labels of an interactive card to trigger its command."""
        if not self._interactive:
            return
        widget.configure(cursor="hand2")
        widget.bind("<Enter>", self._on_enter)
        widget.bind("<Leave>", self._on_leave)
        widget.bind("<ButtonRelease-1>", self._on_click)
        for child in widget.winfo_children():
            if not isinstance(child, (FluentButton, FluentToggleSwitch, FluentEntry, ttk.Combobox)):
                self.bind_click_recursive(child)

    def apply_theme(self, tokens: ThemeTokens) -> None:
        if self._anim:
            self._anim.cancel(self._anim_key)
        self._hovered = False
        self._tokens = tokens
        self._cur_fill = self._target_fill(False)
        _set_canvas_bg_if_changed(self, self._parent_bg(self.master))
        self._set_fill_deep(self.body, self._cur_fill)
        if self._bg_item is not None:
            try:
                self.itemconfigure(self._bg_item, fill=self._cur_fill, outline=tokens.border_card)
            except tk.TclError:
                self._redraw()
        else:
            self._redraw()


class SettingsRowCard(FluentCard):
    """Canonical Windows 11 Settings row: [Icon] [Title / Subtitle] ... [Right Control]."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str,
        subtitle: str,
        icon: str,
        tokens: ThemeTokens,
        fonts: FontPalette,
        anim: Optional[AnimationEngine] = None,
        interactive: bool = False,
        command: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(
            parent,
            tokens=tokens,
            anim=anim,
            radius=8,
            pad_x=16,
            pad_y=12,
            interactive=interactive,
            command=command,
        )
        self._fonts = fonts
        self._icon_key = icon

        self.icon_label = tk.Label(
            self.body,
            text=FluentIcons.get(icon, fonts),
            font=FluentIcons.font(fonts, 14),
            bg=self._cur_fill,
            fg=tokens.text_primary,
            width=2,
        )
        self.icon_label.pack(side=tk.LEFT, padx=(0, 12))

        self.text_frame = tk.Frame(self.body, bg=self._cur_fill)
        self.text_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.title_label = tk.Label(
            self.text_frame,
            text=title,
            font=fonts.spec("semibold", 10),
            bg=self._cur_fill,
            fg=tokens.text_primary,
            anchor="w",
        )
        self.title_label.pack(fill=tk.X)

        self.subtitle_label: Optional[tk.Label] = None
        if subtitle:
            self.subtitle_label = tk.Label(
                self.text_frame,
                text=subtitle,
                font=fonts.spec("text", 9),
                bg=self._cur_fill,
                fg=tokens.text_secondary,
                anchor="w",
                wraplength=520,
                justify=tk.LEFT,
            )
            self.subtitle_label.pack(fill=tk.X, pady=(2, 0))

        self.right_frame = tk.Frame(self.body, bg=self._cur_fill)
        self.right_frame.pack(side=tk.RIGHT, padx=(12, 0))

        if interactive:
            self.bind_click_recursive(self.icon_label)
            self.bind_click_recursive(self.text_frame)

    def apply_theme(self, tokens: ThemeTokens, fonts: Optional[FontPalette] = None) -> None:
        if fonts is not None:
            self._fonts = fonts
        super().apply_theme(tokens)
        self.icon_label.configure(
            bg=self._cur_fill,
            fg=tokens.text_primary,
            text=FluentIcons.get(self._icon_key, self._fonts),
            font=FluentIcons.font(self._fonts, 14),
        )
        self.text_frame.configure(bg=self._cur_fill)
        self.title_label.configure(bg=self._cur_fill, fg=tokens.text_primary, font=self._fonts.spec("semibold", 10))
        if self.subtitle_label:
            self.subtitle_label.configure(bg=self._cur_fill, fg=tokens.text_secondary, font=self._fonts.spec("text", 9))
        self.right_frame.configure(bg=self._cur_fill)


class SettingsExpander(tk.Frame):
    """Collapsible Windows 11 Settings Expander card."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str,
        subtitle: str,
        icon: str,
        tokens: ThemeTokens,
        fonts: FontPalette,
        anim: AnimationEngine,
        expanded: bool = True,
    ) -> None:
        super().__init__(parent, bg=parent.cget("bg"))
        self._tokens = tokens
        self._fonts = fonts
        self._anim = anim
        self._expanded = expanded

        self.header = SettingsRowCard(
            self,
            title=title,
            subtitle=subtitle,
            icon=icon,
            tokens=tokens,
            fonts=fonts,
            anim=anim,
            interactive=True,
            command=self.toggle,
        )
        self.header.pack(fill=tk.X)

        self.chevron = tk.Label(
            self.header.right_frame,
            text=FluentIcons.get("chevron_down" if expanded else "chevron_right", fonts),
            font=FluentIcons.font(fonts, 10),
            bg=self.header._cur_fill,
            fg=tokens.text_secondary,
        )
        self.chevron.pack(side=tk.RIGHT, padx=(4, 2))
        self.header.bind_click_recursive(self.chevron)

        self.content_card = FluentCard(
            self, tokens=tokens, anim=None, radius=8, pad_x=16, pad_y=12, surface="secondary"
        )
        self.content = self.content_card.body
        if expanded:
            self.content_card.pack(fill=tk.X, pady=(2, 0))

    def toggle(self) -> None:
        self._expanded = not self._expanded
        glyph = FluentIcons.get("chevron_down" if self._expanded else "chevron_right", self._fonts)
        self.chevron.configure(text=glyph)
        if self._expanded:
            self.content_card.pack(fill=tk.X, pady=(2, 0))
        else:
            self.content_card.pack_forget()

    def apply_theme(self, tokens: ThemeTokens, fonts: FontPalette) -> None:
        self._tokens = tokens
        self._fonts = fonts
        super().configure(bg=self.master.cget("bg"))
        self.header.apply_theme(tokens, fonts)
        self.chevron.configure(
            bg=self.header._cur_fill,
            fg=tokens.text_secondary,
            text=FluentIcons.get("chevron_down" if self._expanded else "chevron_right", fonts),
            font=FluentIcons.font(fonts, 10),
        )
        self.content_card.apply_theme(tokens)


class FluentBadge(tk.Canvas):
    """Compact rounded status/metadata chip with high-contrast semantic colors."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        tokens: ThemeTokens,
        fonts: FontPalette,
        variant: str = "neutral",
        height: int = 22,
    ) -> None:
        self._text = text
        self._tokens = tokens
        self._fonts = fonts
        self._variant = variant
        self._badge_h = height
        self._last_size: tuple[int, int] = (0, 0)

        super().__init__(
            parent,
            width=self._calc_width(),
            height=height,
            bg=self._parent_bg(parent),
            highlightthickness=0,
            bd=0,
        )
        self.bind("<Configure>", self._on_configure)

    def _on_configure(self, e) -> None:
        sz = (e.width, e.height)
        if sz == self._last_size or e.width <= 2 or e.height <= 2:
            return
        self._last_size = sz
        self._redraw()

    def _parent_bg(self, parent: tk.Misc) -> str:
        try:
            return parent.cget("bg")
        except Exception:
            return self._tokens.bg_card

    def _calc_width(self) -> int:
        return max(26, int(len(self._text) * 6.8) + 18)

    def _colors(self) -> tuple[str, str]:
        t = self._tokens
        if self._variant == "accent":
            return t.accent_subtle, t.accent if t.is_dark else t.accent
        if self._variant == "success":
            return t.success_bg, t.success_fg
        if self._variant == "warning":
            return t.warning_bg, t.warning_fg
        if self._variant == "danger":
            return t.danger_bg, t.danger_fg
        return t.bg_control, t.text_secondary

    def _redraw(self) -> None:
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2 or h <= 2:
            return
        self.delete("all")
        _set_canvas_bg_if_changed(self, self._parent_bg(self.master))
        bg, fg = self._colors()
        draw_rounded_rect(self, 0, 1, w - 1, h - 2, r=(h - 3) / 2.0, fill=bg, outline="")
        self.create_text(w / 2.0, h / 2.0, text=self._text, font=self._fonts.spec("semibold", 8), fill=fg)

    def set_text(self, text: str, variant: Optional[str] = None) -> None:
        self._text = text
        if variant is not None:
            self._variant = variant
        super().configure(width=self._calc_width())
        self._redraw()

    def apply_theme(self, tokens: ThemeTokens, fonts: FontPalette) -> None:
        self._tokens = tokens
        self._fonts = fonts
        self._redraw()


class FluentProgressBar(tk.Canvas):
    """Smooth Windows 11 progress bar with value easing and optional active shimmer."""

    def __init__(
        self,
        parent: tk.Misc,
        tokens: ThemeTokens,
        anim: AnimationEngine,
        height: int = 6,
    ) -> None:
        self._tokens = tokens
        self._anim = anim
        self._value = 0.0
        self._active = False
        self._shimmer_pos = -0.2
        self._anim_key = f"pbar_{id(self)}"
        self._track_item: Optional[int] = None
        self._fill_item: Optional[int] = None
        self._shimmer_item: Optional[int] = None
        self._last_size: tuple[int, int] = (0, 0)

        super().__init__(
            parent,
            height=height,
            bg=self._parent_bg(parent),
            highlightthickness=0,
            bd=0,
        )
        self.bind("<Configure>", self._on_configure)

    def _on_configure(self, e) -> None:
        sz = (e.width, e.height)
        if sz == self._last_size or e.width <= 2 or e.height <= 2:
            return
        self._last_size = sz
        if self._track_item is not None:
            try:
                self.coords(self._track_item, *_rounded_rect_points(0, 0, e.width - 1, e.height - 1, e.height / 2.0))
                self._update_bars()
                return
            except tk.TclError:
                pass
        self._redraw()

    def _parent_bg(self, parent: tk.Misc) -> str:
        try:
            return parent.cget("bg")
        except Exception:
            return self._tokens.bg_footer

    def set_progress(self, fraction: float) -> None:
        target = max(0.0, min(1.0, fraction))
        start = self._value

        def _step(p: float) -> None:
            self._value = start + (target - start) * p
            self._update_bars()

        self._anim.animate(self._anim_key, 220, _step, easing=ease_out_quart)

    def set_active(self, active: bool) -> None:
        self._active = active
        loop_key = f"{self._anim_key}_shimmer"
        if active and self._anim.enabled:
            def _tick(elapsed: float) -> None:
                self._shimmer_pos = (elapsed * 0.85) % 1.4 - 0.2
                self._update_bars()

            self._anim.start_loop(loop_key, _tick)
        else:
            self._anim.stop_loop(loop_key)
            self._update_bars()

    def _update_bars(self) -> None:
        if self._track_item is None or self._fill_item is None or self._shimmer_item is None:
            self._redraw()
            return
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2 or h <= 2:
            return
        r = h / 2.0
        fill_w = max(0.0, (w - 1) * self._value)
        try:
            self.itemconfigure(self._track_item, fill=self._tokens.border_control)
            if fill_w >= 2.0:
                self.coords(self._fill_item, *_rounded_rect_points(0, 0, fill_w, h - 1, r))
                self.itemconfigure(self._fill_item, fill=self._tokens.accent, state="normal")
                if self._active and self._anim.enabled:
                    sx1 = self._shimmer_pos * fill_w
                    sx2 = min(fill_w, sx1 + max(24.0, fill_w * 0.28))
                    sx1 = max(0.0, sx1)
                    if sx2 - sx1 > 4:
                        shimmer_col = lerp_color(self._tokens.accent, "#FFFFFF", 0.45)
                        self.coords(self._shimmer_item, *_rounded_rect_points(sx1, 0, sx2, h - 1, r))
                        self.itemconfigure(self._shimmer_item, fill=shimmer_col, state="normal")
                    else:
                        self.itemconfigure(self._shimmer_item, state="hidden")
                else:
                    self.itemconfigure(self._shimmer_item, state="hidden")
            elif self._active:
                ind_w = max(36.0, w * 0.25)
                pos = max(0.0, min(1.0, self._shimmer_pos))
                sx1 = pos * (w - ind_w)
                self.coords(self._fill_item, *_rounded_rect_points(sx1, 0, sx1 + ind_w, h - 1, r))
                self.itemconfigure(self._fill_item, fill=self._tokens.accent, state="normal")
                self.itemconfigure(self._shimmer_item, state="hidden")
            else:
                self.itemconfigure(self._fill_item, state="hidden")
                self.itemconfigure(self._shimmer_item, state="hidden")
        except tk.TclError:
            self._redraw()

    def _redraw(self) -> None:
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2 or h <= 2:
            return
        self.delete("all")
        _set_canvas_bg_if_changed(self, self._parent_bg(self.master))

        r = h / 2.0
        self._track_item = draw_rounded_rect(self, 0, 0, w - 1, h - 1, r=r, fill=self._tokens.border_control, outline="")
        self._fill_item = draw_rounded_rect(self, 0, 0, max(2.0, r * 2), h - 1, r=r, fill=self._tokens.accent, outline="", state="hidden")
        self._shimmer_item = draw_rounded_rect(self, 0, 0, max(2.0, r * 2), h - 1, r=r, fill=self._tokens.accent, outline="", state="hidden")
        self._update_bars()

    def apply_theme(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self._redraw()


class FluentProgressRing(tk.Canvas):
    """Windows 11 indeterminate spinning ProgressRing."""

    def __init__(
        self,
        parent: tk.Misc,
        tokens: ThemeTokens,
        anim: AnimationEngine,
        size: int = 18,
    ) -> None:
        self._tokens = tokens
        self._anim = anim
        self._size = size
        self._running = False
        self._angle = 90.0
        self._extent = 95.0
        self._loop_key = f"ring_{id(self)}"
        self._arc_item: Optional[int] = None

        super().__init__(
            parent,
            width=size,
            height=size,
            bg=self._parent_bg(parent),
            highlightthickness=0,
            bd=0,
        )

    def _parent_bg(self, parent: tk.Misc) -> str:
        try:
            return parent.cget("bg")
        except Exception:
            return self._tokens.bg_footer

    def set_running(self, running: bool) -> None:
        self._running = running
        if running:
            def _tick(elapsed: float) -> None:
                self._angle = (90.0 - elapsed * 290.0) % 360.0
                self._extent = 75.0 + 48.0 * (0.5 + 0.5 * math.sin(elapsed * 3.8))
                self._update_arc()

            self._anim.start_loop(self._loop_key, _tick)
            self._update_arc()
        else:
            self._anim.stop_loop(self._loop_key)
            if self._arc_item is not None:
                try:
                    self.itemconfigure(self._arc_item, state="hidden")
                except tk.TclError:
                    pass

    def _update_arc(self) -> None:
        if self._arc_item is None:
            self._redraw()
            return
        try:
            if not self._running:
                self.itemconfigure(self._arc_item, state="hidden")
                return
            self.itemconfigure(
                self._arc_item,
                start=self._angle,
                extent=self._extent,
                outline=self._tokens.accent,
                state="normal",
            )
        except tk.TclError:
            self._redraw()

    def _redraw(self) -> None:
        _set_canvas_bg_if_changed(self, self._parent_bg(self.master))
        if self._arc_item is None:
            pad = 2
            s = self._size
            self._arc_item = self.create_arc(
                pad,
                pad,
                s - pad,
                s - pad,
                start=self._angle,
                extent=self._extent,
                style=tk.ARC,
                outline=self._tokens.accent,
                width=2.5,
                state="normal" if self._running else "hidden",
            )
        else:
            self._update_arc()

    def apply_theme(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self._redraw()


class FluentToast(tk.Canvas):
    """Floating Windows 11 InfoBar toast notification with slide-in & auto-dismiss."""

    def __init__(
        self,
        parent: tk.Misc,
        tokens: ThemeTokens,
        fonts: FontPalette,
        anim: AnimationEngine,
    ) -> None:
        self._tokens = tokens
        self._fonts = fonts
        self._anim = anim
        self._text = ""
        self._level = "info"
        self._visible = False
        self._y = -58.0
        self._last_int_y = -58
        self._dismiss_id: Optional[str] = None
        self._hovered = False
        self._anim_key = f"toast_{id(self)}"

        super().__init__(
            parent,
            width=360,
            height=44,
            bg=tokens.bg_content,
            highlightthickness=0,
            bd=0,
        )
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonRelease-1>", self._on_click)
        self.bind("<Destroy>", self._on_destroy)

    def _on_destroy(self, e) -> None:
        if e.widget is self and self._dismiss_id is not None:
            try:
                self.after_cancel(self._dismiss_id)
            except tk.TclError:
                pass
            self._dismiss_id = None

    def _colors(self) -> tuple[str, str, str]:
        t = self._tokens
        if self._level == "success":
            return t.success_bg, t.success_fg, "check"
        if self._level == "warning":
            return t.warning_bg, t.warning_fg, "warning"
        if self._level == "error":
            return t.danger_bg, t.danger_fg, "error"
        return t.info_bg, t.info_fg, "info"

    def show(self, message: str, level: str = "info", duration_ms: int = 3400) -> None:
        self._text = message
        self._level = level
        if self._dismiss_id is not None:
            try:
                self.after_cancel(self._dismiss_id)
            except tk.TclError:
                pass
            self._dismiss_id = None

        est_w = max(240, min(460, int(len(message) * 6.8) + 84))
        super().configure(width=est_w, height=44)
        self._redraw()

        self._visible = True
        self._last_int_y = int(round(self._y))
        self.place(relx=1.0, x=-20, y=self._last_int_y, anchor="ne")
        tk.Widget.lift(self)

        start_y = self._y

        def _step(p: float) -> None:
            self._y = start_y + (14.0 - start_y) * p
            iy = int(round(self._y))
            if iy != self._last_int_y:
                self._last_int_y = iy
                self.place_configure(y=iy)

        self._anim.animate(self._anim_key, 220, _step, easing=ease_out_quart)
        self._schedule_dismiss(duration_ms)

    def _schedule_dismiss(self, duration_ms: int) -> None:
        if self._dismiss_id is not None:
            try:
                self.after_cancel(self._dismiss_id)
            except tk.TclError:
                pass
        if duration_ms > 0:
            self._dismiss_id = self.after(duration_ms, self.hide)

    def hide(self) -> None:
        if not self._visible:
            return
        self._dismiss_id = None
        start_y = self._y

        def _step(p: float) -> None:
            self._y = start_y + (-58.0 - start_y) * p
            iy = int(round(self._y))
            if iy != self._last_int_y:
                self._last_int_y = iy
                self.place_configure(y=iy)

        def _done() -> None:
            self._visible = False
            try:
                self.place_forget()
            except tk.TclError:
                pass

        self._anim.animate(self._anim_key, 170, _step, easing=ease_out_cubic, on_complete=_done)

    def _on_enter(self, _e) -> None:
        self._hovered = True
        if self._dismiss_id is not None:
            try:
                self.after_cancel(self._dismiss_id)
            except tk.TclError:
                pass
            self._dismiss_id = None

    def _on_leave(self, _e) -> None:
        self._hovered = False
        if self._visible:
            self._schedule_dismiss(1800)

    def _on_click(self, _e) -> None:
        self.hide()

    def _redraw(self) -> None:
        w = int(self.cget("width"))
        h = int(self.cget("height"))
        self.delete("all")
        _set_canvas_bg_if_changed(self, self._tokens.bg_content)
        bg, fg, icon_key = self._colors()
        draw_rounded_rect(self, 1, 1, w - 2, h - 2, r=8, fill=bg, outline=fg, width=1)
        self.create_text(18, h / 2.0, text=FluentIcons.get(icon_key, self._fonts), font=FluentIcons.font(self._fonts, 12), fill=fg)
        self.create_text(
            36,
            h / 2.0,
            text=self._text,
            font=self._fonts.spec("semibold", 9),
            fill=self._tokens.text_primary,
            anchor="w",
            width=w - 72,
        )
        self.create_text(
            w - 18,
            h / 2.0,
            text=FluentIcons.get("close", self._fonts),
            font=FluentIcons.font(self._fonts, 9),
            fill=self._tokens.text_secondary,
        )

    def apply_theme(self, tokens: ThemeTokens, fonts: FontPalette) -> None:
        self._tokens = tokens
        self._fonts = fonts
        if self._visible:
            self._redraw()


class ThemePreviewCard(tk.Canvas):
    """Visual thumbnail selector for Light / Dark / System theme mode."""

    def __init__(
        self,
        parent: tk.Misc,
        mode: ThemeMode,
        tokens: ThemeTokens,
        fonts: FontPalette,
        anim: AnimationEngine,
        selected: bool,
        on_select: Callable[[ThemeMode], None],
    ) -> None:
        self._mode = mode
        self._tokens = tokens
        self._fonts = fonts
        self._anim = anim
        self._selected = selected
        self._on_select = on_select
        self._hovered = False
        self._last_size: tuple[int, int] = (0, 0)

        super().__init__(
            parent,
            width=168,
            height=134,
            bg=parent.cget("bg"),
            highlightthickness=0,
            bd=0,
            cursor="hand2",
            takefocus=1,
        )
        self.bind("<Configure>", self._on_configure)
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<ButtonRelease-1>", lambda _e: self._on_select(self._mode))
        self.bind("<Return>", lambda _e: self._on_select(self._mode))
        self.bind("<space>", lambda _e: self._on_select(self._mode))

    def _on_configure(self, e) -> None:
        sz = (e.width, e.height)
        if sz == self._last_size or e.width <= 2 or e.height <= 2:
            return
        self._last_size = sz
        self._redraw()

    def _set_hover(self, hovered: bool) -> None:
        self._hovered = hovered
        self._redraw()

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self._redraw()

    def _draw_mini_window(self, x1: float, y1: float, x2: float, y2: float, dark: bool) -> None:
        shell = "#202020" if dark else "#F3F3F3"
        card = "#2B2B2B" if dark else "#FFFFFF"
        border = "#3A3A3A" if dark else "#E0E0E0"
        line = "#555555" if dark else "#CFCFCF"
        acc = get_accent_swatch(self._tokens.accent_preset, dark)

        self.create_rectangle(x1, y1, x2, y2, fill=shell, outline="")
        # Mini sidebar
        mid = x1 + 40
        self.create_rectangle(x1, y1, mid, y2, fill="#1B1B1B" if dark else "#EAEAEA", outline="")
        self.create_rectangle(x1 + 8, y1 + 14, mid - 8, y1 + 20, fill=acc, outline="")
        self.create_rectangle(x1 + 8, y1 + 28, mid - 12, y1 + 33, fill=line, outline="")
        self.create_rectangle(x1 + 8, y1 + 40, mid - 10, y1 + 45, fill=line, outline="")

        # Mini cards
        cx1, cx2 = mid + 10, x2 - 10
        if cx2 > cx1 + 12:
            self.create_rectangle(cx1, y1 + 14, cx2, y1 + 44, fill=card, outline=border, width=1)
            self.create_rectangle(cx1 + 8, y1 + 22, min(cx2 - 8, cx1 + 56), y1 + 27, fill=line, outline="")
            self.create_rectangle(cx1 + 8, y1 + 32, min(cx2 - 16, cx1 + 42), y1 + 36, fill=border, outline="")

            self.create_rectangle(cx1, y1 + 52, cx2, y1 + 80, fill=card, outline=border, width=1)
            self.create_rectangle(cx1 + 8, y1 + 61, min(cx2 - 20, cx1 + 48), y1 + 66, fill=line, outline="")
            if cx2 - 34 > cx1 + 8:
                self.create_rectangle(cx2 - 30, y1 + 59, cx2 - 8, y1 + 72, fill=acc, outline="")

    def _redraw(self) -> None:
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2 or h <= 2:
            return
        self.delete("all")
        t = self._tokens
        _set_canvas_bg_if_changed(self, self.master.cget("bg"))

        bx1, by1, bx2, by2 = 6, 6, w - 6, h - 30
        if self._mode == ThemeMode.LIGHT:
            self._draw_mini_window(bx1 + 2, by1 + 2, bx2 - 2, by2 - 2, dark=False)
        elif self._mode == ThemeMode.DARK:
            self._draw_mini_window(bx1 + 2, by1 + 2, bx2 - 2, by2 - 2, dark=True)
        else:
            split_x = (bx1 + bx2) / 2.0
            self._draw_mini_window(bx1 + 2, by1 + 2, split_x, by2 - 2, dark=False)
            self._draw_mini_window(split_x, by1 + 2, bx2 - 2, by2 - 2, dark=True)
            self.create_line(split_x, by1 + 2, split_x, by2 - 2, fill=t.accent, width=1)

        border_col = t.accent if self._selected else (t.border_control_bottom if self._hovered else t.border_control)
        border_w = 2 if self._selected else 1
        draw_rounded_rect(self, bx1, by1, bx2, by2, r=8, fill="", outline=border_col, width=border_w)

        if self._selected:
            draw_rounded_rect(self, bx2 - 24, by1 + 8, bx2 - 8, by1 + 24, r=8, fill=t.accent, outline="")
            self.create_text(
                bx2 - 16,
                by1 + 16,
                text=FluentIcons.get("check", self._fonts),
                font=FluentIcons.font(self._fonts, 8),
                fill=t.text_on_accent,
            )

        self.create_text(
            w / 2.0,
            h - 14,
            text=self._mode.label_vi,
            font=self._fonts.spec("semibold" if self._selected else "text", 9),
            fill=t.accent if self._selected else t.text_primary,
        )

    def apply_theme(self, tokens: ThemeTokens, fonts: FontPalette) -> None:
        self._tokens = tokens
        self._fonts = fonts
        self._redraw()


class AccentSwatchButton(tk.Canvas):
    """Rounded color swatch for picking Windows 11 accent preset."""

    def __init__(
        self,
        parent: tk.Misc,
        preset: AccentPreset,
        tokens: ThemeTokens,
        fonts: FontPalette,
        selected: bool,
        on_select: Callable[[AccentPreset], None],
    ) -> None:
        self._preset = preset
        self._tokens = tokens
        self._fonts = fonts
        self._selected = selected
        self._on_select = on_select
        self._hovered = False
        self._last_size: tuple[int, int] = (0, 0)

        super().__init__(
            parent,
            width=46,
            height=46,
            bg=parent.cget("bg"),
            highlightthickness=0,
            bd=0,
            cursor="hand2",
            takefocus=1,
        )
        self.bind("<Configure>", self._on_configure)
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<ButtonRelease-1>", lambda _e: self._on_select(self._preset))

    def _on_configure(self, e) -> None:
        sz = (e.width, e.height)
        if sz == self._last_size or e.width <= 2 or e.height <= 2:
            return
        self._last_size = sz
        self._redraw()

    def _set_hover(self, hovered: bool) -> None:
        self._hovered = hovered
        self._redraw()

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self._redraw()

    def _redraw(self) -> None:
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2 or h <= 2:
            return
        self.delete("all")
        _set_canvas_bg_if_changed(self, self.master.cget("bg"))
        swatch = get_accent_swatch(self._preset, self._tokens.is_dark)
        if self._selected or self._hovered:
            draw_rounded_rect(
                self,
                2,
                2,
                w - 3,
                h - 3,
                r=10,
                fill="",
                outline=swatch if self._selected else self._tokens.border_control_bottom,
                width=2 if self._selected else 1,
            )
        draw_rounded_rect(self, 7, 7, w - 8, h - 8, r=7, fill=swatch, outline="")
        if self._selected:
            fg = "#000000" if self._tokens.is_dark else "#FFFFFF"
            self.create_text(
                w / 2.0,
                h / 2.0,
                text=FluentIcons.get("check", self._fonts),
                font=FluentIcons.font(self._fonts, 11),
                fill=fg,
            )

    def apply_theme(self, tokens: ThemeTokens, fonts: FontPalette) -> None:
        self._tokens = tokens
        self._fonts = fonts
        self._redraw()


class ScrollableSettingsPage(tk.Frame):
    """Smooth vertical scrollable container with auto-hiding Fluent scrollbar."""

    def __init__(
        self,
        parent: tk.Misc,
        tokens: ThemeTokens,
        pad_x: int = 28,
        pad_y: int = 20,
        anim: Optional[AnimationEngine] = None,
        max_content_width: int = 1040,
    ) -> None:
        super().__init__(parent, bg=tokens.bg_content)
        self._tokens = tokens
        self._pad_x = pad_x
        self._pad_y = pad_y
        self._anim = anim
        self._max_content_width = max_content_width
        self._scroll_anim_key = f"scroll_{id(self)}"
        self._scroll_target_px = 0.0
        self._scroll_cur_px = 0.0
        self._applied_w = 0
        self._pending_w = 0
        self._last_apply_ts = 0.0
        self._resize_after_id: Optional[str] = None
        self._last_inner_size: tuple[int, int] = (0, 0)
        self._last_canvas_h = 0

        self.canvas = tk.Canvas(self, bg=tokens.bg_content, highlightthickness=0, bd=0)
        self.vsb = ttk.Scrollbar(
            self, orient=tk.VERTICAL, style="Fluent.Vertical.TScrollbar", command=self.canvas.yview
        )
        self.canvas.configure(yscrollcommand=self.vsb.set)

        self.inner = tk.Frame(self.canvas, bg=tokens.bg_content)
        self._win_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")

        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.bind("<Destroy>", self._on_destroy)

    def _on_destroy(self, e) -> None:
        if e.widget is self and self._resize_after_id is not None:
            try:
                self.after_cancel(self._resize_after_id)
            except tk.TclError:
                pass
            self._resize_after_id = None

    def _update_scrollbar_visibility(self) -> None:
        total_h = self._last_inner_size[1]
        view_h = self._last_canvas_h
        if view_h <= 1:
            return
        mapped = bool(self.vsb.winfo_ismapped())
        if not mapped and total_h > view_h + 2:
            self.vsb.pack(side=tk.RIGHT, fill=tk.Y)
        elif mapped and total_h <= view_h - 2:
            self.vsb.pack_forget()

    def _on_inner_configure(self, e) -> None:
        sz = (e.width, e.height)
        if sz == self._last_inner_size:
            return
        self._last_inner_size = sz
        self.canvas.configure(scrollregion=(0, 0, e.width, e.height))
        self._update_scrollbar_visibility()

    def _apply_inner_width(self, target_w: int) -> None:
        self._applied_w = target_w
        self._last_apply_ts = time.perf_counter()
        try:
            self.canvas.itemconfigure(self._win_id, width=target_w)
        except tk.TclError:
            pass

    def _flush_inner_width(self) -> None:
        self._resize_after_id = None
        if self._pending_w > 0 and self._pending_w != self._applied_w:
            self._apply_inner_width(self._pending_w)

    def _on_canvas_configure(self, e) -> None:
        if e.height != self._last_canvas_h:
            self._last_canvas_h = e.height
            self._update_scrollbar_visibility()

        if e.width <= 1:
            return
        target_w = min(e.width, self._max_content_width) if self._max_content_width > 0 else e.width
        if target_w == self._applied_w:
            self._pending_w = target_w
            return

        if self._applied_w == 0:
            self._apply_inner_width(target_w)
            return

        # Leading + trailing debounce (64ms) prevents relayouting 80+ HWNDs during rapid drag
        self._pending_w = target_w
        if self._resize_after_id is not None:
            try:
                self.after_cancel(self._resize_after_id)
            except tk.TclError:
                pass
        self._resize_after_id = self.after(64, self._flush_inner_width)

    def scroll_units(self, delta: int) -> None:
        self.canvas.yview_scroll(delta, "units")

    def smooth_scroll(self, wheel_delta: int, step_px: float = 84.0) -> None:
        """Smoothly ease vertical scrolling for Windows mouse wheel events."""
        total_h = float(self._last_inner_size[1] or self.inner.winfo_height())
        if total_h <= 0.0:
            return
        view_h = max(1.0, float(self._last_canvas_h or self.canvas.winfo_height()))
        max_scroll = max(0.0, total_h - view_h)
        if max_scroll <= 1.0:
            return

        if self._anim is None or not self._anim.enabled:
            delta = -1 if wheel_delta > 0 else 1
            self.canvas.yview_scroll(delta * 2, "units")
            return

        first_frac = self.canvas.yview()[0]
        cur_px = first_frac * total_h
        if self._scroll_anim_key not in self._anim._tweens:
            self._scroll_target_px = cur_px
            self._scroll_cur_px = cur_px

        notches = wheel_delta / 120.0 if abs(wheel_delta) >= 40 else (-1.0 if wheel_delta < 0 else 1.0)
        self._scroll_target_px = max(0.0, min(max_scroll, self._scroll_target_px - notches * step_px))
        start_px = self._scroll_cur_px
        target_px = self._scroll_target_px

        def _step(p: float) -> None:
            px = start_px + (target_px - start_px) * p
            self._scroll_cur_px = px
            self.canvas.yview_moveto(px / total_h)

        self._anim.animate(self._scroll_anim_key, 160, _step, easing=ease_out_cubic)

    def reset_scroll(self) -> None:
        if self._anim is not None:
            self._anim.cancel(self._scroll_anim_key)
        self._scroll_target_px = 0.0
        self._scroll_cur_px = 0.0
        self.canvas.yview_moveto(0.0)

    def apply_theme(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        super().configure(bg=tokens.bg_content)
        self.canvas.configure(bg=tokens.bg_content)
        self.inner.configure(bg=tokens.bg_content)


class FluentNavSidebar(tk.Frame):
    """Windows 11 Settings left NavigationView with sliding active accent indicator pill."""

    ITEM_HEIGHT = 40
    ITEM_GAP = 4

    def __init__(
        self,
        parent: tk.Misc,
        tokens: ThemeTokens,
        fonts: FontPalette,
        anim: AnimationEngine,
        items: list[tuple[str, str, str]],
        footer_item: tuple[str, str, str],
        search_var: tk.StringVar,
        on_select: Callable[[str], None],
        on_toggle_theme: Callable[[], None],
        on_search_submit: Callable[[], None],
        width: int = 256,
    ) -> None:
        super().__init__(parent, width=width, bg=tokens.bg_shell)
        self.pack_propagate(False)
        self._tokens = tokens
        self._fonts = fonts
        self._anim = anim
        self._items = items
        self._footer_item = footer_item
        self._on_select = on_select
        self._on_toggle_theme = on_toggle_theme
        self._active_key = items[0][0]
        self._hovered_key: Optional[str] = None
        self._badges: dict[str, str] = {}
        self._indicator_y = 0.0
        self._indicator_anim_key = "nav_indicator"

        # Top app identity header
        self.header = tk.Frame(self, bg=tokens.bg_shell)
        self.header.pack(fill=tk.X, padx=16, pady=(16, 12))

        self.emblem = tk.Canvas(self.header, width=42, height=42, bg=tokens.bg_shell, highlightthickness=0, bd=0)
        self.emblem.pack(side=tk.LEFT, padx=(0, 11))

        id_text = tk.Frame(self.header, bg=tokens.bg_shell)
        id_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.app_title = tk.Label(
            id_text,
            text="Modpack Installer",
            font=fonts.spec("semibold", 11),
            bg=tokens.bg_shell,
            fg=tokens.text_primary,
            anchor="w",
        )
        self.app_title.pack(fill=tk.X)
        self.app_subtitle = tk.Label(
            id_text,
            text="Chưa chọn modpack",
            font=fonts.spec("text", 8),
            bg=tokens.bg_shell,
            fg=tokens.text_secondary,
            anchor="w",
        )
        self.app_subtitle.pack(fill=tk.X)
        self._id_text = id_text

        # Sidebar quick search
        self.search_wrap = tk.Frame(self, bg=tokens.bg_shell)
        self.search_wrap.pack(fill=tk.X, padx=12, pady=(0, 10))
        self.search_entry = FluentEntry(
            self.search_wrap,
            variable=search_var,
            tokens=tokens,
            fonts=fonts,
            placeholder="Tìm mod...",
            icon="search",
            height=32,
        )
        self.search_entry.pack(fill=tk.X)
        self.search_entry.entry.bind("<Return>", lambda _e: on_search_submit())

        # Main navigation Canvas (holds items + smoothly gliding accent indicator pill)
        list_h = len(items) * (self.ITEM_HEIGHT + self.ITEM_GAP) + 8
        self.nav_canvas = tk.Canvas(
            self,
            bg=tokens.bg_shell,
            height=list_h,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.nav_canvas.pack(fill=tk.X, padx=8, pady=(2, 0))
        self._nav_last_size: tuple[int, int] = (0, 0)
        self._footer_last_size: tuple[int, int] = (0, 0)
        self.nav_canvas.bind("<Configure>", self._on_nav_configure)
        self.nav_canvas.bind("<Motion>", self._on_nav_motion)
        self.nav_canvas.bind("<Leave>", self._on_nav_leave)
        self.nav_canvas.bind("<ButtonRelease-1>", self._on_nav_click)

        # Spacer
        self.spacer = tk.Frame(self, bg=tokens.bg_shell)
        self.spacer.pack(fill=tk.BOTH, expand=True)

        # Footer divider + Quick theme toggle + Personalization item
        self.footer_divider = tk.Frame(self, height=1, bg=tokens.divider)
        self.footer_divider.pack(fill=tk.X, padx=12, pady=(6, 8))

        self.theme_btn = FluentButton(
            self,
            text=self._theme_toggle_label(),
            command=self._on_toggle_theme,
            tokens=tokens,
            fonts=fonts,
            anim=anim,
            variant="subtle",
            icon="sun" if tokens.is_dark else "moon",
            height=36,
        )
        self.theme_btn.pack(fill=tk.X, padx=8, pady=(0, 4))

        self.footer_canvas = tk.Canvas(
            self,
            bg=tokens.bg_shell,
            height=self.ITEM_HEIGHT + 4,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.footer_canvas.pack(fill=tk.X, padx=8, pady=(0, 12))
        self.footer_canvas.bind("<Configure>", self._on_footer_configure)
        self.footer_canvas.bind("<Enter>", lambda _e: self._set_footer_hover(True))
        self.footer_canvas.bind("<Leave>", lambda _e: self._set_footer_hover(False))
        self.footer_canvas.bind("<ButtonRelease-1>", lambda _e: self._on_select(self._footer_item[0]))

        self._footer_hovered = False
        self._indicator_y = self._item_y(self._active_key) or 4.0
        self._indicator_stretch = 0.0
        self._redraw_emblem()

    def _on_nav_configure(self, e) -> None:
        sz = (e.width, e.height)
        if sz == self._nav_last_size or e.width <= 4:
            return
        self._nav_last_size = sz
        self._redraw_nav()

    def _on_footer_configure(self, e) -> None:
        sz = (e.width, e.height)
        if sz == self._footer_last_size or e.width <= 4:
            return
        self._footer_last_size = sz
        self._redraw_footer()

    def _theme_toggle_label(self) -> str:
        return "Chuyển sang Sáng" if self._tokens.is_dark else "Chuyển sang Tối"

    def _item_y(self, key: str) -> Optional[float]:
        for idx, (k, _lbl, _ico) in enumerate(self._items):
            if k == key:
                return 2.0 + idx * (self.ITEM_HEIGHT + self.ITEM_GAP)
        return None

    def _hit_test_nav(self, y: int) -> Optional[str]:
        for idx, (k, _lbl, _ico) in enumerate(self._items):
            top = 2 + idx * (self.ITEM_HEIGHT + self.ITEM_GAP)
            if top <= y <= top + self.ITEM_HEIGHT:
                return k
        return None

    def _on_nav_motion(self, e) -> None:
        key = self._hit_test_nav(e.y)
        if key != self._hovered_key:
            self._hovered_key = key
            self._redraw_nav()

    def _on_nav_leave(self, _e) -> None:
        if self._hovered_key is not None:
            self._hovered_key = None
            self._redraw_nav()

    def _on_nav_click(self, e) -> None:
        key = self._hit_test_nav(e.y)
        if key:
            self._on_select(key)

    def _set_footer_hover(self, hovered: bool) -> None:
        self._footer_hovered = hovered
        self._redraw_footer()

    def set_subtitle(self, text: str) -> None:
        short = text if len(text) <= 28 else text[:27] + "\u2026"
        self.app_subtitle.configure(text=short)

    def set_badge(self, key: str, text: str) -> None:
        if text:
            self._badges[key] = text
        else:
            self._badges.pop(key, None)
        self._redraw_nav()

    def set_active(self, key: str, animate: bool = True) -> None:
        self._active_key = key
        target_y = self._item_y(key)
        if target_y is not None:
            start_y = self._indicator_y
            travel = abs(target_y - start_y)
            self._redraw_nav()
            if animate and self._anim.enabled and travel > 0.5:
                max_stretch = min(14.0, travel * 0.22)

                def _step(p: float) -> None:
                    self._indicator_y = start_y + (target_y - start_y) * p
                    self._indicator_stretch = max_stretch * math.sin(math.pi * p)
                    self._redraw_pill()

                def _done() -> None:
                    self._indicator_stretch = 0.0
                    self._redraw_pill()

                self._anim.animate(
                    self._indicator_anim_key,
                    220,
                    _step,
                    easing=ease_out_quart,
                    on_complete=_done,
                )
            else:
                self._indicator_y = target_y
                self._indicator_stretch = 0.0
                self._redraw_pill()
        else:
            self._indicator_stretch = 0.0
            self._redraw_nav()
        self._redraw_footer()

    def _redraw_pill(self) -> None:
        c = self.nav_canvas
        c.delete("nav_pill")
        if self._item_y(self._active_key) is not None:
            iy_mid = self._indicator_y + self.ITEM_HEIGHT / 2.0
            half_h = 9.0 + self._indicator_stretch * 0.5
            draw_rounded_rect(
                c,
                4,
                iy_mid - half_h,
                7.5,
                iy_mid + half_h,
                r=2,
                fill=self._tokens.accent,
                outline="",
                tags="nav_pill",
            )

    def _redraw_emblem(self) -> None:
        self.emblem.delete("all")
        _set_canvas_bg_if_changed(self.emblem, self._tokens.bg_shell)
        draw_app_emblem(self.emblem, 21, 21, 38, self._tokens)

    def _redraw_nav(self) -> None:
        c = self.nav_canvas
        w = c.winfo_width()
        if w <= 4:
            return
        c.delete("all")
        t = self._tokens
        _set_canvas_bg_if_changed(c, t.bg_shell)

        for idx, (key, label, icon_key) in enumerate(self._items):
            y1 = 2 + idx * (self.ITEM_HEIGHT + self.ITEM_GAP)
            y2 = y1 + self.ITEM_HEIGHT
            cy = (y1 + y2) / 2.0
            is_active = key == self._active_key
            is_hover = key == self._hovered_key

            if is_active:
                draw_rounded_rect(c, 2, y1, w - 3, y2, r=6, fill=t.bg_nav_active, outline="")
            elif is_hover:
                draw_rounded_rect(c, 2, y1, w - 3, y2, r=6, fill=t.bg_nav_hover, outline="")

            fg = t.text_primary if (is_active or is_hover) else t.text_secondary
            c.create_text(
                28,
                cy,
                text=FluentIcons.get(icon_key, self._fonts),
                font=FluentIcons.font(self._fonts, 12),
                fill=t.accent if is_active else fg,
            )
            c.create_text(
                48,
                cy,
                text=label,
                font=self._fonts.spec("semibold" if is_active else "text", 10),
                fill=fg,
                anchor="w",
            )

            badge_text = self._badges.get(key)
            if badge_text:
                bw = max(24, int(len(badge_text) * 6.5) + 12)
                bx2 = w - 12
                bx1 = bx2 - bw
                draw_rounded_rect(
                    c,
                    bx1,
                    cy - 9,
                    bx2,
                    cy + 9,
                    r=9,
                    fill=t.accent_subtle if is_active else t.bg_card,
                    outline=t.border_card,
                    width=1,
                )
                c.create_text(
                    (bx1 + bx2) / 2.0,
                    cy,
                    text=badge_text,
                    font=self._fonts.spec("semibold", 8),
                    fill=t.accent if is_active else t.text_secondary,
                )

        # Sliding 3px accent pill indicator for main nav items
        self._redraw_pill()

    def _redraw_footer(self) -> None:
        c = self.footer_canvas
        w = c.winfo_width()
        if w <= 4:
            return
        c.delete("all")
        t = self._tokens
        _set_canvas_bg_if_changed(c, t.bg_shell)

        key, label, icon_key = self._footer_item
        is_active = key == self._active_key
        y1, y2 = 2, self.ITEM_HEIGHT + 2
        cy = (y1 + y2) / 2.0

        if is_active:
            draw_rounded_rect(c, 2, y1, w - 3, y2, r=6, fill=t.bg_nav_active, outline="")
            draw_rounded_rect(c, 4, cy - 9, 7.5, cy + 9, r=2, fill=t.accent, outline="")
        elif self._footer_hovered:
            draw_rounded_rect(c, 2, y1, w - 3, y2, r=6, fill=t.bg_nav_hover, outline="")

        fg = t.text_primary if (is_active or self._footer_hovered) else t.text_secondary
        c.create_text(
            28,
            cy,
            text=FluentIcons.get(icon_key, self._fonts),
            font=FluentIcons.font(self._fonts, 12),
            fill=t.accent if is_active else fg,
        )
        c.create_text(
            48,
            cy,
            text=label,
            font=self._fonts.spec("semibold" if is_active else "text", 10),
            fill=fg,
            anchor="w",
        )

    def apply_theme(self, tokens: ThemeTokens, fonts: FontPalette) -> None:
        self._tokens = tokens
        self._fonts = fonts
        super().configure(bg=tokens.bg_shell)
        self.header.configure(bg=tokens.bg_shell)
        self._id_text.configure(bg=tokens.bg_shell)
        self.app_title.configure(bg=tokens.bg_shell, fg=tokens.text_primary, font=fonts.spec("semibold", 11))
        self.app_subtitle.configure(bg=tokens.bg_shell, fg=tokens.text_secondary, font=fonts.spec("text", 8))
        self.search_wrap.configure(bg=tokens.bg_shell)
        self.search_entry.apply_theme(tokens, fonts)
        self.spacer.configure(bg=tokens.bg_shell)
        self.footer_divider.configure(bg=tokens.divider)
        self.theme_btn.set_text(self._theme_toggle_label())
        self.theme_btn.set_icon("sun" if tokens.is_dark else "moon")
        self.theme_btn.apply_theme(tokens, fonts)
        self._redraw_emblem()
        self._redraw_nav()
        self._redraw_footer()
