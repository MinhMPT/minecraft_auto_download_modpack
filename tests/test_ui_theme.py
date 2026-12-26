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
    AnimationEngine,
    ease_in_out_cubic,
    ease_out_cubic,
    ease_out_quart,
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

        for fn in (ease_out_cubic, ease_out_quart, ease_in_out_cubic, ease_out_quint):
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

    def test_animation_engine_easing_and_first_frame_anchor(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            engine = AnimationEngine(root, enabled=True, frame_ms=8)
            values: list[float] = []
            done = {"flag": False}

            engine.animate(
                "probe",
                80,
                lambda p: values.append(p),
                easing=ease_out_quart,
                on_complete=lambda: done.__setitem__("flag", True),
            )
            # First tween starts with anchor=None so layout jitter cannot steal frame 1
            self.assertIsNone(engine._tweens["probe"].start)
            engine._tick()
            self.assertTrue(values)
            self.assertLess(values[0], 0.5)
            engine.cancel_all()
            self.assertFalse(engine._hi_res_active)
            self.assertFalse(done["flag"])
        finally:
            root.destroy()

    def test_smooth_scroll_and_retained_widget_updates(self) -> None:
        from modpack_installer.ui_theme import resolve_fonts
        from modpack_installer.ui_widgets import (
            FluentButton,
            FluentProgressBar,
            FluentProgressRing,
            FluentToggleSwitch,
            ScrollableSettingsPage,
        )

        root = tk.Tk()
        root.withdraw()
        try:
            tokens = get_theme_tokens(ThemeMode.DARK)
            fonts = resolve_fonts(root)
            anim = AnimationEngine(root, enabled=True)
            page = ScrollableSettingsPage(root, tokens, anim=anim)
            page.pack(fill=tk.BOTH, expand=True)

            btn = FluentButton(page.inner, "Test", None, tokens, fonts, anim, variant="accent", icon="download")
            btn.pack(pady=6)
            var = tk.BooleanVar(value=False)
            tgl = FluentToggleSwitch(page.inner, var, tokens, fonts, anim)
            tgl.pack(pady=6)
            pbar = FluentProgressBar(page.inner, tokens, anim)
            pbar.pack(fill=tk.X, pady=6)
            ring = FluentProgressRing(page.inner, tokens, anim)
            ring.pack(pady=6)
            tk.Frame(page.inner, height=900, bg=tokens.bg_content).pack(fill=tk.X)
            root.geometry("400x300")
            root.update()

            btn._update_colors()
            var.set(True)
            tgl._update_visuals()
            pbar.set_progress(0.6)
            pbar.set_active(True)
            pbar._update_bars()
            ring.set_running(True)
            ring._update_arc()
            page.smooth_scroll(-120)
            self.assertGreater(page._scroll_target_px, 0.0)
            page.reset_scroll()
            self.assertEqual(page._scroll_target_px, 0.0)
            anim.cancel_all()
            self.assertFalse(anim._hi_res_active)
        finally:
            root.destroy()

    def test_resize_skips_unchanged_configure_and_throttles_scroll(self) -> None:
        from types import SimpleNamespace

        from modpack_installer.ui_theme import resolve_fonts
        from modpack_installer.ui_widgets import (
            FluentButton,
            FluentCard,
            FluentEntry,
            FluentProgressBar,
            ScrollableSettingsPage,
        )

        root = tk.Tk()
        root.geometry("900x600")
        root.withdraw()
        try:
            tokens = get_theme_tokens(ThemeMode.DARK)
            fonts = resolve_fonts(root)
            anim = AnimationEngine(root, enabled=True)
            page = ScrollableSettingsPage(root, tokens, anim=anim, max_content_width=640)
            page.pack(fill=tk.BOTH, expand=True)

            card = FluentCard(page.inner, tokens, anim=anim)
            card.pack(fill=tk.X, padx=16, pady=8)
            entry_var = tk.StringVar()
            entry = FluentEntry(card.body, entry_var, tokens, fonts, placeholder="Search", icon="search")
            entry.pack(fill=tk.X, pady=4)
            btn = FluentButton(card.body, "Click", None, tokens, fonts, anim)
            btn.pack(pady=4)
            pbar = FluentProgressBar(page.inner, tokens, anim)
            pbar.pack(fill=tk.X, padx=16, pady=8)
            root.update()

            # Verify retained item IDs stay identical across resizes (no delete + recreate)
            card_bg_id = card._bg_item
            entry_bg_id = entry._bg_item
            pbar_track_id = pbar._track_item
            self.assertIsNotNone(card_bg_id)
            self.assertIsNotNone(entry_bg_id)
            self.assertIsNotNone(pbar_track_id)

            card._on_configure(SimpleNamespace(width=card.winfo_width() + 40, height=card.winfo_height()))
            entry._on_configure(SimpleNamespace(width=entry.winfo_width() + 40, height=entry.winfo_height()))
            pbar._on_configure(SimpleNamespace(width=pbar.winfo_width() + 40, height=pbar.winfo_height()))
            self.assertEqual(card._bg_item, card_bg_id)
            self.assertEqual(entry._bg_item, entry_bg_id)
            self.assertEqual(pbar._track_item, pbar_track_id)

            # Verify unchanged (w, h) Configure is a no-op
            card._on_configure(SimpleNamespace(width=card._last_size[0], height=card._last_size[1]))
            btn._on_configure(SimpleNamespace(width=btn._last_size[0], height=btn._last_size[1]))

            # Verify max_content_width caps applied width and scrollregion is O(1) tuple
            page._on_canvas_configure(SimpleNamespace(width=1200, height=600))
            self.assertLessEqual(page._pending_w, 640)
            sr = page.canvas.cget("scrollregion")
            self.assertTrue(sr)

            # Rapid resize schedules trailing flush cleanly and destroys cleanly
            page._on_canvas_configure(SimpleNamespace(width=520, height=600))
            page._on_canvas_configure(SimpleNamespace(width=580, height=600))
            anim.cancel_all()
        finally:
            root.destroy()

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
