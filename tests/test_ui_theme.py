from __future__ import annotations

import json
import sys
import tempfile
import tkinter as tk
import unittest
import zipfile
from pathlib import Path
from unittest import mock

_SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from modpack_installer.gui import ModpackInstallerApp
from modpack_installer.ui_animations import (
    ease_in_out_cubic,
    ease_out_cubic,
    ease_out_quint,
    lerp_color,
)
from modpack_installer.ui_logo import render_stone_logo_ico, render_stone_logo_png
from modpack_installer.ui_theme import (
    AccentPreset,
    ThemeMode,
    UiPreferences,
    contrast_ratio,
    get_theme_tokens,
    load_ui_preferences,
    save_ui_preferences,
)


def _create_sample_mrpack(path: Path) -> None:
    index = {
        "formatVersion": 1,
        "game": "minecraft",
        "versionId": "1.2.3",
        "name": "SmokeTestPack",
        "dependencies": {
            "minecraft": "1.20.4",
            "fabric-loader": "0.15.7",
        },
        "files": [
            {
                "path": "mods/sodium-fabric-0.5.8.jar",
                "hashes": {"sha1": "a" * 40, "sha512": "b" * 128},
                "env": {"client": "required", "server": "unsupported"},
                "downloads": ["https://cdn.modrinth.com/data/sodium/sodium.jar"],
                "fileSize": 950000,
            },
            {
                "path": "mods/lithium-fabric-0.12.1.jar",
                "hashes": {"sha1": "c" * 40, "sha512": "d" * 128},
                "env": {"client": "required", "server": "required"},
                "downloads": ["https://cdn.modrinth.com/data/lithium/lithium.jar"],
                "fileSize": 650000,
            },
            {
                "path": "shaderpacks/Complementary.zip",
                "hashes": {"sha1": "e" * 40, "sha512": "f" * 128},
                "env": {"client": "optional", "server": "unsupported"},
                "downloads": ["https://cdn.modrinth.com/data/comp/comp.zip"],
                "fileSize": 250000,
            },
        ],
    }
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("modrinth.index.json", json.dumps(index))
        zf.writestr("overrides/config/example.toml", "enabled = true\n")


class TestUiThemeAndAnimations(unittest.TestCase):
    def test_wcag_contrast_light_and_dark_all_accents(self) -> None:
        for mode in (ThemeMode.LIGHT, ThemeMode.DARK):
            for accent in AccentPreset:
                t = get_theme_tokens(mode, accent)
                for bg_name, bg in (
                    ("bg_shell", t.bg_shell),
                    ("bg_card", t.bg_card),
                    ("bg_control", t.bg_control),
                ):
                    self.assertGreaterEqual(
                        contrast_ratio(t.text_primary, bg),
                        4.5,
                        f"{mode.value}/{accent.value}: text_primary on {bg_name}",
                    )
                    self.assertGreaterEqual(
                        contrast_ratio(t.text_secondary, bg),
                        4.5,
                        f"{mode.value}/{accent.value}: text_secondary on {bg_name}",
                    )
                self.assertGreaterEqual(
                    contrast_ratio(t.text_on_accent, t.accent),
                    4.5,
                    f"{mode.value}/{accent.value}: text_on_accent on accent",
                )

    def test_lerp_color_and_easing(self) -> None:
        self.assertEqual(lerp_color("#000000", "#FFFFFF", 0.0), "#000000")
        self.assertEqual(lerp_color("#000000", "#FFFFFF", 1.0), "#FFFFFF")
        self.assertEqual(lerp_color("#000000", "#FFFFFF", -0.5), "#000000")
        self.assertEqual(lerp_color("#000000", "#FFFFFF", 1.5), "#FFFFFF")
        self.assertEqual(lerp_color("#000000", "#FEFEFE", 0.5), "#7F7F7F")

        for fn in (ease_out_cubic, ease_in_out_cubic, ease_out_quint):
            self.assertAlmostEqual(fn(0.0), 0.0, places=6)
            self.assertAlmostEqual(fn(1.0), 1.0, places=6)
            self.assertGreater(fn(0.5), 0.0)
            self.assertLessEqual(fn(0.5), 1.0)
        self.assertGreater(ease_out_cubic(0.5), 0.5)
        self.assertAlmostEqual(ease_in_out_cubic(0.5), 0.5, places=6)

    def test_preferences_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "nested" / "ui_settings.json"
            prefs = UiPreferences(
                theme_mode=ThemeMode.DARK,
                accent=AccentPreset.MINECRAFT_EMERALD,
                animations_enabled=False,
            )
            save_ui_preferences(prefs, cfg)
            loaded = load_ui_preferences(cfg)
            self.assertEqual(loaded.theme_mode, ThemeMode.DARK)
            self.assertEqual(loaded.accent, AccentPreset.MINECRAFT_EMERALD)
            self.assertFalse(loaded.animations_enabled)

            # Corrupt file falls back gracefully
            cfg.write_text("{not valid json", encoding="utf-8")
            fallback = load_ui_preferences(cfg)
            self.assertEqual(fallback.theme_mode, ThemeMode.SYSTEM)
            self.assertEqual(fallback.accent, AccentPreset.WINDOWS_BLUE)

    def test_stone_logo_png_generation(self) -> None:
        import struct
        import zlib

        for with_badge in (False, True):
            png = render_stone_logo_png(
                size=64,
                with_badge=with_badge,
                badge_bg=(249, 249, 249),
                badge_border=(229, 229, 229),
            )
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
            w, h, bit_depth, color_type = struct.unpack("!IIBB", png[16:26])
            self.assertEqual((w, h, bit_depth, color_type), (64, 64, 8, 6))

            # Decode IDAT to verify transparent corners and opaque stone center
            idat_data = b""
            pos = 8
            while pos < len(png):
                length = struct.unpack("!I", png[pos : pos + 4])[0]
                ctype = png[pos + 4 : pos + 8]
                if ctype == b"IDAT":
                    idat_data += png[pos + 8 : pos + 8 + length]
                pos += 12 + length
            raw = zlib.decompress(idat_data)
            stride = 64 * 4 + 1
            corner_alpha = raw[0 * stride + 1 + 3]
            center_alpha = raw[32 * stride + 1 + 32 * 4 + 3]
            self.assertEqual(corner_alpha, 0)
            self.assertEqual(center_alpha, 255)

    def test_stone_logo_ico_generation(self) -> None:
        import struct

        ico_bytes = render_stone_logo_ico()
        reserved, itype, count = struct.unpack("<HHH", ico_bytes[:6])
        self.assertEqual((reserved, itype, count), (0, 1, 7))

        expected_sizes = [16, 24, 32, 48, 64, 128, 256]
        for i, exp_sz in enumerate(expected_sizes):
            w, h, _cols, _res, _planes, bpp, sz, off = struct.unpack("<BBBBHHII", ico_bytes[6 + i * 16 : 22 + i * 16])
            self.assertEqual(w or 256, exp_sz)
            self.assertEqual(h or 256, exp_sz)
            self.assertEqual(bpp, 32)
            payload = ico_bytes[off : off + sz]
            if exp_sz < 256:
                self.assertTrue(payload.startswith(b"\x28\x00\x00\x00"), f"{exp_sz}px must use BITMAPINFOHEADER DIB")
            else:
                self.assertTrue(payload.startswith(b"\x89PNG\r\n\x1a\n"), "256px must use PNG payload")

        asset_path = Path(__file__).resolve().parent.parent / "assets" / "app_icon.ico"
        self.assertTrue(asset_path.is_file(), "assets/app_icon.ico should exist in repository")
        self.assertEqual(asset_path.read_bytes(), ico_bytes)

    def test_fluent_card_hover_never_changes_height(self) -> None:
        from modpack_installer.ui_animations import AnimationEngine
        from modpack_installer.ui_theme import resolve_fonts
        from modpack_installer.ui_widgets import ScrollableSettingsPage, SettingsRowCard

        root = tk.Tk()
        root.withdraw()
        try:
            tokens = get_theme_tokens(ThemeMode.DARK)
            fonts = resolve_fonts(root)
            anim = AnimationEngine(root, enabled=True)
            page = ScrollableSettingsPage(root, tokens)
            page.pack(fill=tk.BOTH, expand=True)
            card = SettingsRowCard(
                page.inner,
                title="Truy cập nhanh",
                subtitle="Không được thay đổi chiều cao khi rê chuột",
                icon="mods",
                tokens=tokens,
                fonts=fonts,
                anim=anim,
                interactive=True,
            )
            card.pack(fill=tk.X, padx=20, pady=10)
            root.update()

            init_h = card.winfo_height()
            init_reqh = card.winfo_reqheight()

            # Simulate intermediate hover animation frames and verify zero reqheight spike
            for color in ("#2D2D2D", "#303030", "#323232", "#2F2F2F", "#2B2B2B"):
                card._apply_hover_color(color)
                self.assertEqual(card.winfo_reqheight(), init_reqh)
                self.assertEqual(card.winfo_height(), init_h)
                root.update_idletasks()
                self.assertEqual(card.winfo_reqheight(), init_reqh)
                self.assertEqual(card.winfo_height(), init_h)

            # Duplicate enter calls stay stable; leave returns cleanly
            card._on_enter(None)
            self.assertTrue(card._hovered)
            card._on_enter(None)
            self.assertTrue(card._hovered)
            card._on_leave(None)
            self.assertFalse(card._hovered)
            self.assertEqual(card.winfo_reqheight(), init_reqh)
            self.assertEqual(card.winfo_height(), init_h)

            # Theme switch keeps geometry stable too
            card.apply_theme(get_theme_tokens(ThemeMode.LIGHT))
            self.assertEqual(card.winfo_reqheight(), init_reqh)
            anim.cancel_all()
        finally:
            root.destroy()

    def test_gui_smoke_navigation_theme_and_pack_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pack_path = Path(tmp) / "smoke.mrpack"
            _create_sample_mrpack(pack_path)
            pref_path = Path(tmp) / "ui_settings.json"

            with (
                mock.patch("modpack_installer.gui.save_ui_preferences", lambda p: save_ui_preferences(p, pref_path)),
                mock.patch("modpack_installer.gui.load_ui_preferences", lambda: load_ui_preferences(pref_path)),
                mock.patch("modpack_installer.gui.messagebox.showinfo"),
            ):
                root = tk.Tk()
                root.withdraw()
                app = ModpackInstallerApp(root, initial_pack=str(pack_path), initial_mc_dir=tmp)
                try:
                    root.update_idletasks()
                    self.assertTrue(hasattr(root, "_app_logo_icons"))
                    self.assertEqual(len(root._app_logo_icons), 2)
                    self.assertIsNotNone(app.pack)
                    self.assertEqual(len(app.tree.get_children()), 3)

                    # Navigate across all 6 pages
                    for page_key in ("mods", "options", "loader", "logs", "appearance", "overview"):
                        app._navigate(page_key)
                        root.update_idletasks()
                        self.assertEqual(app._current_page, page_key)

                    # Theme switching: Light -> Dark -> Light
                    app._set_theme_mode(ThemeMode.LIGHT)
                    self.assertFalse(app.tokens.is_dark)
                    app._set_theme_mode(ThemeMode.DARK)
                    self.assertTrue(app.tokens.is_dark)
                    app._set_theme_mode(ThemeMode.LIGHT)
                    self.assertFalse(app.tokens.is_dark)

                    # Accent switching
                    for preset in AccentPreset:
                        app._set_accent_preset(preset)
                        self.assertEqual(app.tokens.accent_preset, preset)

                    # Toggle animations off/on
                    app._set_animations_enabled(False)
                    self.assertFalse(app.anim.enabled)
                    app._set_animations_enabled(True)
                    self.assertTrue(app.anim.enabled)

                    # Filter by search query
                    app.search_var.set("lithium")
                    root.update_idletasks()
                    self.assertEqual(len(app.tree.get_children()), 1)
                    app.search_var.set("")
                    root.update_idletasks()
                    self.assertEqual(len(app.tree.get_children()), 3)

                    # Toggle selection
                    app._toggle_index(0)
                    self.assertFalse(app.pack.files[0].selected)
                    app._toggle_index(0)
                    self.assertTrue(app.pack.files[0].selected)

                    # Apply Server/LAN mode
                    app._apply_server_mode()
                    self.assertFalse(app.opt_resourcepacks.get())
                    self.assertFalse(app.opt_shaderpacks.get())
                    self.assertFalse(app.pack.files[2].selected)  # shaderpack
                finally:
                    app._on_close()


if __name__ == "__main__":
    unittest.main()
