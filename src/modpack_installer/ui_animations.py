from __future__ import annotations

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
    start: float
    duration_s: float
    on_update: Callable[[float], None]
    easing: Callable[[float], float]
    on_complete: Optional[Callable[[], None]]


@dataclass
class _Loop:
    start: float
    on_tick: Callable[[float], None]


class AnimationEngine:
    """Single-loop, cancellable animation scheduler for Tkinter widgets."""

    def __init__(self, root: tk.Misc, enabled: bool = True, frame_ms: int = 16) -> None:
        self.root = root
        self.enabled = enabled
        self.frame_ms = max(8, frame_ms)
        self._tweens: dict[str, _Tween] = {}
        self._loops: dict[str, _Loop] = {}
        self._after_id: Optional[str] = None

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

        self._tweens[key] = _Tween(
            start=time.perf_counter(),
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
            try:
                self._after_id = self.root.after(self.frame_ms, self._tick)
            except tk.TclError:
                self._after_id = None

    def _stop_timer(self) -> None:
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _tick(self) -> None:
        self._after_id = None
        now = time.perf_counter()

        # Process finite tweens
        finished: list[tuple[str, Optional[Callable[[], None]]]] = []
        for key, tween in list(self._tweens.items()):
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
