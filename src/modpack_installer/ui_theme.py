from __future__ import annotations

import json
import os
import sys
import tkinter as tk
import tkinter.font as tkfont
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from tkinter import ttk
from typing import Optional


class ThemeMode(str, Enum):
    LIGHT = "light"
    DARK = "dark"
    SYSTEM = "system"

    @property
    def label_vi(self) -> str:
        labels = {
            ThemeMode.LIGHT: "Sáng",
            ThemeMode.DARK: "Tối",
            ThemeMode.SYSTEM: "Theo hệ thống",
        }
        return labels[self]


class AccentPreset(str, Enum):
    WINDOWS_BLUE = "blue"
    MINECRAFT_EMERALD = "emerald"
    AMETHYST = "amethyst"
    AMBER = "amber"

    @property
    def label_vi(self) -> str:
        labels = {
            AccentPreset.WINDOWS_BLUE: "Windows Blue",
            AccentPreset.MINECRAFT_EMERALD: "Minecraft Emerald",
            AccentPreset.AMETHYST: "Amethyst",
            AccentPreset.AMBER: "Amber",
        }
        return labels[self]


# (accent, accent_hover, accent_press, accent_subtle, text_on_accent)
_ACCENT_LIGHT: dict[AccentPreset, tuple[str, str, str, str, str]] = {
    AccentPreset.WINDOWS_BLUE: ("#0067C0", "#1975C5", "#0058A3", "#EBF3FC", "#FFFFFF"),
    AccentPreset.MINECRAFT_EMERALD: ("#0F7B0F", "#168C16", "#0B650B", "#E6F4E6", "#FFFFFF"),
    AccentPreset.AMETHYST: ("#6B46C1", "#7C58CE", "#5938A8", "#F1ECFB", "#FFFFFF"),
    AccentPreset.AMBER: ("#9D5D00", "#B36B00", "#854E00", "#FFF4CE", "#FFFFFF"),
}

_ACCENT_DARK: dict[AccentPreset, tuple[str, str, str, str, str]] = {
    AccentPreset.WINDOWS_BLUE: ("#60CDFF", "#75D4FF", "#4CBBE8", "#1C3442", "#000000"),
    AccentPreset.MINECRAFT_EMERALD: ("#6CCB5F", "#7FD674", "#59BA4D", "#1D3520", "#000000"),
    AccentPreset.AMETHYST: ("#C299FF", "#D0B0FF", "#B080FF", "#2F2342", "#000000"),
    AccentPreset.AMBER: ("#FCE100", "#FFE838", "#E3CB00", "#3D351A", "#000000"),
}


@dataclass(frozen=True)
class ThemeTokens:
    is_dark: bool
    mode_name: str
    accent_preset: AccentPreset

    # Surfaces
    bg_shell: str
    bg_content: str
    bg_card: str
    bg_card_hover: str
    bg_card_secondary: str
    bg_control: str
    bg_control_hover: str
    bg_control_press: str
    bg_nav_hover: str
    bg_nav_active: str
    bg_input: str
    bg_input_focus: str
    bg_table_alt: str
    bg_footer: str

    # Borders & dividers
    border_card: str
    border_control: str
    border_control_bottom: str
    divider: str

    # Text
    text_primary: str
    text_secondary: str
    text_disabled: str

    # Toggle off-state
    toggle_off_bg: str
    toggle_off_border: str
    toggle_off_thumb: str

    # Accent
    accent: str
    accent_hover: str
    accent_press: str
    accent_subtle: str
    text_on_accent: str

    # Semantic status
    success_fg: str
    success_bg: str
    warning_fg: str
    warning_bg: str
    danger_fg: str
    danger_bg: str
    info_fg: str
    info_bg: str


def _relative_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    r, g, b = (int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))

    def _lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast_ratio(hex1: str, hex2: str) -> float:
    """Compute WCAG 2.1 contrast ratio between two hex colors."""
    l1 = _relative_luminance(hex1)
    l2 = _relative_luminance(hex2)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def detect_system_theme() -> str:
    """Return 'dark' or 'light' based on Windows Personalize registry setting."""
    if sys.platform == "win32":
        try:
            import winreg

            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            )
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            winreg.CloseKey(key)
            return "light" if value else "dark"
        except Exception:
            pass
    return "light"


def detect_reduced_motion() -> bool:
    """Return True if Windows client-area animations are disabled."""
    if sys.platform == "win32":
        try:
            import ctypes

            SPI_GETCLIENTAREAANIMATION = 0x1042
            enabled = ctypes.c_int(1)
            ok = ctypes.windll.user32.SystemParametersInfoW(
                SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0
            )
            if ok:
                return enabled.value == 0
        except Exception:
            pass
    return False


def get_theme_tokens(
    mode: ThemeMode,
    accent: AccentPreset = AccentPreset.WINDOWS_BLUE,
) -> ThemeTokens:
    resolved = detect_system_theme() if mode == ThemeMode.SYSTEM else mode.value
    is_dark = resolved == "dark"

    if is_dark:
        acc, acc_h, acc_p, acc_s, on_acc = _ACCENT_DARK.get(
            accent, _ACCENT_DARK[AccentPreset.WINDOWS_BLUE]
        )
        return ThemeTokens(
            is_dark=True,
            mode_name="dark",
            accent_preset=accent,
            bg_shell="#202020",
            bg_content="#202020",
            bg_card="#2B2B2B",
            bg_card_hover="#323232",
            bg_card_secondary="#262626",
            bg_control="#333333",
            bg_control_hover="#3C3C3C",
            bg_control_press="#292929",
            bg_nav_hover="#2D2D2D",
            bg_nav_active="#333333",
            bg_input="#2D2D2D",
            bg_input_focus="#1F1F1F",
            bg_table_alt="#2F2F2F",
            bg_footer="#1C1C1C",
            border_card="#3A3A3A",
            border_control="#474747",
            border_control_bottom="#9A9A9A",
            divider="#343434",
            text_primary="#FFFFFF",
            text_secondary="#C5C5C5",
            text_disabled="#787878",
            toggle_off_bg="#2B2B2B",
            toggle_off_border="#9A9A9A",
            toggle_off_thumb="#CFCFCF",
            accent=acc,
            accent_hover=acc_h,
            accent_press=acc_p,
            accent_subtle=acc_s,
            text_on_accent=on_acc,
            success_fg="#6CCB5F",
            success_bg="#1D3520",
            warning_fg="#FCE100",
            warning_bg="#3D351A",
            danger_fg="#FF99A4",
            danger_bg="#442726",
            info_fg="#60CDFF",
            info_bg="#1C3442",
        )

    acc, acc_h, acc_p, acc_s, on_acc = _ACCENT_LIGHT.get(
        accent, _ACCENT_LIGHT[AccentPreset.WINDOWS_BLUE]
    )
    return ThemeTokens(
        is_dark=False,
        mode_name="light",
        accent_preset=accent,
        bg_shell="#F3F3F3",
        bg_content="#F3F3F3",
        bg_card="#FFFFFF",
        bg_card_hover="#F6F6F6",
        bg_card_secondary="#F9F9F9",
        bg_control="#FFFFFF",
        bg_control_hover="#F5F5F5",
        bg_control_press="#EAEAEA",
        bg_nav_hover="#EAEAEA",
        bg_nav_active="#E5E5E5",
        bg_input="#FFFFFF",
        bg_input_focus="#FFFFFF",
        bg_table_alt="#FAFAFA",
        bg_footer="#FAFAFA",
        border_card="#E5E5E5",
        border_control="#D4D4D4",
        border_control_bottom="#8A8A8A",
        divider="#E5E5E5",
        text_primary="#1A1A1A",
        text_secondary="#5D5D5D",
        text_disabled="#9E9E9E",
        toggle_off_bg="#F3F3F3",
        toggle_off_border="#757575",
        toggle_off_thumb="#5D5D5D",
        accent=acc,
        accent_hover=acc_h,
        accent_press=acc_p,
        accent_subtle=acc_s,
        text_on_accent=on_acc,
        success_fg="#0F7B0F",
        success_bg="#DFF6DD",
        warning_fg="#9D5D00",
        warning_bg="#FFF4CE",
        danger_fg="#C42B1C",
        danger_bg="#FDE7E9",
        info_fg="#0067C0",
        info_bg="#EBF3FC",
    )


def get_accent_swatch(preset: AccentPreset, is_dark: bool) -> str:
    table = _ACCENT_DARK if is_dark else _ACCENT_LIGHT
    return table[preset][0]


@dataclass(frozen=True)
class FontPalette:
    display: str
    text: str
    semibold: str
    semibold_weight: str
    mono: str
    icon: Optional[str]

    def spec(self, kind: str, size: int, bold: bool = False) -> tuple:
        if kind == "display":
            return (self.display, size, "bold" if bold else "normal")
        if kind == "semibold":
            return (self.semibold, size, self.semibold_weight)
        if kind == "mono":
            return (self.mono, size, "bold" if bold else "normal")
        if kind == "icon" and self.icon:
            return (self.icon, size)
        return (self.text, size, "bold" if bold else "normal")


def resolve_fonts(root: tk.Tk) -> FontPalette:
    try:
        available = set(tkfont.families(root))
    except Exception:
        available = set()

    def _pick(*candidates: str, default: str = "TkDefaultFont") -> str:
        for name in candidates:
            if name in available:
                return name
        return default

    display = _pick("Segoe UI Variable Display", "Segoe UI", default="TkDefaultFont")
    text = _pick("Segoe UI Variable Text", "Segoe UI", default="TkDefaultFont")
    mono = _pick("Cascadia Mono", "Consolas", "Courier New", default="TkFixedFont")

    if "Segoe UI Variable Text Semibold" in available:
        semibold, semibold_weight = "Segoe UI Variable Text Semibold", "normal"
    elif "Segoe UI Semibold" in available:
        semibold, semibold_weight = "Segoe UI Semibold", "normal"
    else:
        semibold, semibold_weight = text, "bold"

    icon: Optional[str] = None
    for cand in ("Segoe Fluent Icons", "Segoe MDL2 Assets"):
        if cand in available:
            icon = cand
            break

    return FontPalette(
        display=display,
        text=text,
        semibold=semibold,
        semibold_weight=semibold_weight,
        mono=mono,
        icon=icon,
    )


def _hex_to_colorref(hex_color: str) -> int:
    h = hex_color.lstrip("#")
    r = int(h[0:2], 16)
    g = int(h[2:4], 16)
    b = int(h[4:6], 16)
    return (b << 16) | (g << 8) | r


def apply_windows_titlebar_theme(root: tk.Tk, tokens: ThemeTokens) -> None:
    """Apply Windows 11 DWM dark/light mode and caption color to the top-level window."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        if not hwnd:
            hwnd = root.winfo_id()
        dwmapi = ctypes.windll.dwmapi

        DWMWA_USE_IMMERSIVE_DARK_MODE = 20
        DWMWA_CAPTION_COLOR = 35
        DWMWA_TEXT_COLOR = 36

        dark_val = ctypes.c_int(1 if tokens.is_dark else 0)
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark_val), ctypes.sizeof(dark_val)
        )

        caption_color = ctypes.c_uint32(_hex_to_colorref(tokens.bg_shell))
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_CAPTION_COLOR, ctypes.byref(caption_color), ctypes.sizeof(caption_color)
        )

        text_color = ctypes.c_uint32(_hex_to_colorref(tokens.text_primary))
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_TEXT_COLOR, ctypes.byref(text_color), ctypes.sizeof(text_color)
        )
    except Exception:
        pass


def _update_combobox_popdowns(widget: tk.Misc, tokens: ThemeTokens, fonts: FontPalette) -> None:
    """Recursively update Tk popdown Listbox colors on existing ttk.Combobox widgets."""
    try:
        if isinstance(widget, ttk.Combobox):
            popdown = widget.tk.call("ttk::combobox::PopdownWindow", str(widget))
            lb_path = f"{popdown}.f.l"
            widget.tk.call(
                lb_path,
                "configure",
                "-background",
                tokens.bg_card,
                "-foreground",
                tokens.text_primary,
                "-selectbackground",
                tokens.accent,
                "-selectforeground",
                tokens.text_on_accent,
                "-highlightthickness",
                0,
                "-borderwidth",
                0,
                "-font",
                fonts.spec("text", 9),
            )
    except Exception:
        pass
    try:
        for child in widget.winfo_children():
            _update_combobox_popdowns(child, tokens, fonts)
    except Exception:
        pass


def configure_ttk_styles(
    style: ttk.Style,
    root: tk.Tk,
    tokens: ThemeTokens,
    fonts: FontPalette,
) -> None:
    """Configure ttk 'clam' styles to match Windows 11 Fluent Light/Dark theme."""
    try:
        style.theme_use("clam")
    except Exception:
        pass

    # Base frame/label defaults
    style.configure("TFrame", background=tokens.bg_content)
    style.configure("TLabel", background=tokens.bg_content, foreground=tokens.text_primary)

    # Treeview
    style.configure(
        "Fluent.Treeview",
        background=tokens.bg_card,
        fieldbackground=tokens.bg_card,
        foreground=tokens.text_primary,
        borderwidth=0,
        relief="flat",
        rowheight=32,
        font=fonts.spec("text", 9),
    )
    style.map(
        "Fluent.Treeview",
        background=[("selected", tokens.accent_subtle)],
        foreground=[("selected", tokens.text_primary)],
    )
    style.configure(
        "Fluent.Treeview.Heading",
        background=tokens.bg_card_secondary,
        foreground=tokens.text_secondary,
        borderwidth=0,
        relief="flat",
        padding=(8, 7),
        font=fonts.spec("semibold", 9),
    )
    style.map(
        "Fluent.Treeview.Heading",
        background=[("active", tokens.bg_nav_hover), ("pressed", tokens.bg_nav_active)],
        foreground=[("active", tokens.text_primary)],
    )
    style.layout("Fluent.Treeview", [("Fluent.Treeview.treearea", {"sticky": "nswe"})])

    # Combobox
    style.configure(
        "Fluent.TCombobox",
        fieldbackground=tokens.bg_input,
        background=tokens.bg_control,
        foreground=tokens.text_primary,
        arrowcolor=tokens.text_secondary,
        bordercolor=tokens.border_control,
        lightcolor=tokens.border_control,
        darkcolor=tokens.border_control_bottom,
        selectbackground=tokens.bg_input,
        selectforeground=tokens.text_primary,
        padding=(8, 5),
        relief="flat",
        font=fonts.spec("text", 9),
    )
    style.map(
        "Fluent.TCombobox",
        fieldbackground=[("readonly", tokens.bg_control), ("disabled", tokens.bg_card_secondary)],
        background=[("active", tokens.bg_control_hover), ("pressed", tokens.bg_control_press)],
        foreground=[("disabled", tokens.text_disabled), ("readonly", tokens.text_primary)],
        arrowcolor=[("active", tokens.text_primary), ("disabled", tokens.text_disabled)],
        bordercolor=[("focus", tokens.accent), ("active", tokens.border_control_bottom)],
    )

    # Combobox dropdown listbox colors (for newly created popdowns + existing ones)
    root.option_add("*TCombobox*Listbox.background", tokens.bg_card)
    root.option_add("*TCombobox*Listbox.foreground", tokens.text_primary)
    root.option_add("*TCombobox*Listbox.selectBackground", tokens.accent)
    root.option_add("*TCombobox*Listbox.selectForeground", tokens.text_on_accent)
    root.option_add("*TCombobox*Listbox.font", fonts.spec("text", 9))
    _update_combobox_popdowns(root, tokens, fonts)

    # Thin vertical scrollbar
    thumb_color = "#5A5A5A" if tokens.is_dark else "#C2C2C2"
    thumb_active = "#787878" if tokens.is_dark else "#949494"
    style.configure(
        "Fluent.Vertical.TScrollbar",
        background=thumb_color,
        troughcolor=tokens.bg_content,
        bordercolor=tokens.bg_content,
        lightcolor=thumb_color,
        darkcolor=thumb_color,
        arrowcolor=tokens.bg_content,
        arrowsize=0,
        width=8,
        gripcount=0,
        relief="flat",
    )
    style.map(
        "Fluent.Vertical.TScrollbar",
        background=[("active", thumb_active), ("pressed", tokens.accent)],
        lightcolor=[("active", thumb_active), ("pressed", tokens.accent)],
        darkcolor=[("active", thumb_active), ("pressed", tokens.accent)],
    )
    style.layout(
        "Fluent.Vertical.TScrollbar",
        [
            (
                "Vertical.Scrollbar.trough",
                {
                    "sticky": "ns",
                    "children": [
                        ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"}),
                    ],
                },
            )
        ],
    )


@dataclass
class UiPreferences:
    theme_mode: ThemeMode = ThemeMode.SYSTEM
    accent: AccentPreset = AccentPreset.WINDOWS_BLUE
    animations_enabled: bool = True


def default_preferences_path() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "ModpackInstaller" / "ui_settings.json"
    return Path.home() / ".config" / "modpack_installer" / "ui_settings.json"


def load_ui_preferences(path: Optional[Path] = None) -> UiPreferences:
    target = path or default_preferences_path()
    default_anim = not detect_reduced_motion()
    if not target.is_file():
        return UiPreferences(animations_enabled=default_anim)
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        mode_val = raw.get("theme_mode", ThemeMode.SYSTEM.value)
        accent_val = raw.get("accent", AccentPreset.WINDOWS_BLUE.value)
        anim_val = bool(raw.get("animations_enabled", default_anim))
        mode = ThemeMode(mode_val) if mode_val in {m.value for m in ThemeMode} else ThemeMode.SYSTEM
        accent = AccentPreset(accent_val) if accent_val in {a.value for a in AccentPreset} else AccentPreset.WINDOWS_BLUE
        return UiPreferences(theme_mode=mode, accent=accent, animations_enabled=anim_val)
    except Exception:
        return UiPreferences(animations_enabled=default_anim)


def save_ui_preferences(prefs: UiPreferences, path: Optional[Path] = None) -> None:
    target = path or default_preferences_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "theme_mode": prefs.theme_mode.value,
            "accent": prefs.accent.value,
            "animations_enabled": prefs.animations_enabled,
        }
        target.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
