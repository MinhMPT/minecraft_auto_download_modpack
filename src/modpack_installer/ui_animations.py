from __future__ import annotations

import sys
import time
import tkinter as tk
from dataclasses import dataclass
from typing import Callable, Optional


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_to_hex(r: float, g: float, b: float) -> str:
    ri = max(0, min(255, int(round(r))))
    gi = max(0, min(255, int(round(g))))
    bi = max(0, min(255, int(round(b))))
    return f"#{ri:02X}{gi:02X}{bi:02X}"


def lerp_color(c1: str, c2: str, t: float) -> str:
    """Linearly interpolate between two hex colors, clamping t to [0.0, 1.0]."""
    clamped = 0.0 if t < 0.0 else 1.0 if t > 1.0 else t
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    return rgb_to_hex(
        r1 + (r2 - r1) * clamped,
        g1 + (g2 - g1) * clamped,
        b1 + (b2 - b1) * clamped,
    )


def linear(t: float) -> float:
    return 0.0 if t < 0.0 else 1.0 if t > 1.0 else t


def ease_out_cubic(t: float) -> float:
    u = 1.0 - linear(t)
    return 1.0 - u * u * u


def ease_out_quart(t: float) -> float:
    u = 1.0 - linear(t)
    u2 = u * u
    return 1.0 - u2 * u2


def ease_in_out_cubic(t: float) -> float:
    x = linear(t)
    if x < 0.5:
        return 4.0 * x * x * x
    u = -2.0 * x + 2.0
    return 1.0 - (u * u * u) / 2.0


def ease_out_quint(t: float) -> float:
    u = 1.0 - linear(t)
    return 1.0 - u * u * u * u * u


@dataclass
class _Tween:
    start: Optional[float]
    duration_s: float
    on_update: Callable[[float], None]
    easing: Callable[[float], float]
    on_complete: Optional[Callable[[], None]]


@dataclass
class _Loop:
    start: float
    on_tick: Callable[[float], None]


class AnimationEngine:
    """High-precision, deadline-paced, cancellable animation scheduler for Tkinter."""

    def __init__(self, root: tk.Misc, enabled: bool = True, frame_ms: int = 8) -> None:
        self.root = root
        self.enabled = enabled
        self.frame_ms = max(4, frame_ms)
        self._tweens: dict[str, _Tween] = {}
        self._loops: dict[str, _Loop] = {}
        self._after_id: Optional[str] = None
        self._next_deadline: Optional[float] = None
        self._hi_res_active = False

    def _set_hi_res_timer(self, active: bool) -> None:
        """Toggle 1ms multimedia timer resolution on Windows only while animating."""
        if sys.platform != "win32" or self._hi_res_active == active:
            return
        try:
            import ctypes

            if active:
                ctypes.windll.winmm.timeBeginPeriod(1)
                self._hi_res_active = True
            else:
                ctypes.windll.winmm.timeEndPeriod(1)
                self._hi_res_active = False
        except Exception:
            self._hi_res_active = False

    def animate(
        self,
        key: str,
        duration_ms: int,
        on_update: Callable[[float], None],
        easing: Callable[[float], float] = ease_out_cubic,
        on_complete: Optional[Callable[[], None]] = None,
    ) -> None:
        """Start or replace a keyed animation. Completes instantly if disabled."""
        self._tweens.pop(key, None)
        if not self.enabled or duration_ms <= 0:
            try:
                on_update(1.0)
            except tk.TclError:
                return
            if on_complete is not None:
                try:
                    on_complete()
                except tk.TclError:
                    pass
            return

        # Anchor start time on the first rendered tick so synchronous layout
        # before frame 1 never steals opening duration from the animation.
        self._tweens[key] = _Tween(
            start=None,
            duration_s=duration_ms / 1000.0,
            on_update=on_update,
            easing=easing,
            on_complete=on_complete,
        )
        self._ensure_running()

    def start_loop(self, key: str, on_tick: Callable[[float], None]) -> None:
        """Start a continuous indicator animation (e.g. spinner or shimmer)."""
        self._loops[key] = _Loop(start=time.perf_counter(), on_tick=on_tick)
        self._ensure_running()

    def stop_loop(self, key: str) -> None:
        self._loops.pop(key, None)
        if not self._tweens and not self._loops:
            self._stop_timer()

    def cancel(self, key: str) -> None:
        self._tweens.pop(key, None)
        self._loops.pop(key, None)
        if not self._tweens and not self._loops:
            self._stop_timer()

    def cancel_all(self) -> None:
        self._tweens.clear()
        self._loops.clear()
        self._stop_timer()

    def _ensure_running(self) -> None:
        if self._after_id is None:
            self._set_hi_res_timer(True)
            step_s = self.frame_ms / 1000.0
            now = time.perf_counter()
            if self._next_deadline is None or now >= self._next_deadline:
                delay_ms = self.frame_ms
                self._next_deadline = now + step_s
            else:
                delay_ms = max(1, int(round((self._next_deadline - now) * 1000.0)))
            try:
                self._after_id = self.root.after(delay_ms, self._tick)
            except tk.TclError:
                self._after_id = None
                self._next_deadline = None
                self._set_hi_res_timer(False)

    def _stop_timer(self) -> None:
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        self._next_deadline = None
        self._set_hi_res_timer(False)

    def _tick(self) -> None:
        self._after_id = None
        now = time.perf_counter()
        step_s = self.frame_ms / 1000.0
        if self._next_deadline is None:
            self._next_deadline = now + step_s
        else:
            self._next_deadline += step_s
            if self._next_deadline <= now:
                self._next_deadline = now + step_s

        # Process finite tweens
        finished: list[tuple[str, Optional[Callable[[], None]]]] = []
        for key, tween in list(self._tweens.items()):
            if tween.start is None:
                tween.start = now - step_s
            raw = (now - tween.start) / tween.duration_s
            if raw >= 1.0:
                progress = 1.0
                finished.append((key, tween.on_complete))
            else:
                progress = tween.easing(raw)
            try:
                tween.on_update(progress)
            except tk.TclError:
                self._tweens.pop(key, None)
                continue
            if raw >= 1.0 and key in self._tweens:
                self._tweens.pop(key, None)

        for key, cb in finished:
            if cb is not None and key not in self._tweens:
                try:
                    cb()
                except tk.TclError:
                    pass

        # Process continuous loops
        for key, loop in list(self._loops.items()):
            elapsed = now - loop.start
            try:
                loop.on_tick(elapsed)
            except tk.TclError:
                self._loops.pop(key, None)

        if self._tweens or self._loops:
            self._ensure_running()
        else:
            self._next_deadline = None
            self._set_hi_res_timer(False)
