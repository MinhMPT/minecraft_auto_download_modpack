from __future__ import annotations

import os
import queue
import threading
import tkinter as tk
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from .downloader import (
    default_minecraft_dir,
    install_modpack,
    resolve_modpack_metadata,
)
from .exporter import apply_server_lan_filter, export_modlist
from .loader import (
    LauncherType,
    create_or_update_launcher_profile,
    download_loader_installer,
    parse_loader_spec,
    run_loader_installer,
)
from .models import DownloadSummary, InstallOptions, ModpackFile, ModpackInfo, PackFormat
from .parser import parse_modpack
from .ui_animations import AnimationEngine, ease_out_cubic, lerp_color
from .ui_logo import apply_window_icon
from .ui_theme import (
    AccentPreset,
    FontPalette,
    ThemeMode,
    ThemeTokens,
    UiPreferences,
    apply_windows_titlebar_theme,
    configure_ttk_styles,
    get_theme_tokens,
    load_ui_preferences,
    resolve_fonts,
    save_ui_preferences,
)
from .ui_widgets import (
    AccentSwatchButton,
    FluentBadge,
    FluentButton,
    FluentCard,
    FluentEntry,
    FluentIcons,
    FluentNavSidebar,
    FluentProgressBar,
    FluentProgressRing,
    FluentStepper,
    FluentToast,
    FluentToggleSwitch,
    ScrollableSettingsPage,
    SettingsExpander,
    SettingsRowCard,
    ThemePreviewCard,
    draw_app_emblem,
)


def _format_size(size_bytes: int) -> str:
    if size_bytes <= 0:
        return "-"
    size = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0:
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024.0
    return f"{size:.1f} TB"


_NAV_ITEMS: list[tuple[str, str, str]] = [
    ("overview", "Tổng quan", "home"),
    ("mods", "Danh sách Mods", "mods"),
    ("options", "Tùy chọn cài đặt", "settings"),
    ("loader", "Mod Loader & Launcher", "loader"),
    ("logs", "Nhật ký hoạt động", "logs"),
]
_FOOTER_ITEM: tuple[str, str, str] = ("appearance", "Cá nhân hóa", "appearance")


class ModpackInstallerApp:
    def __init__(self, root: tk.Tk, initial_pack: Optional[str] = None, initial_mc_dir: Optional[str] = None):
        self.root = root
        self.root.title("Minecraft Modpack Installer")
        self.root.geometry("1120x780")
        self.root.minsize(920, 640)
        apply_window_icon(self.root)

        self.pack: Optional[ModpackInfo] = None
        self.manual_files: list[ModpackFile] = []
        self.cancel_event = threading.Event()
        self.worker_thread: Optional[threading.Thread] = None
        self.ui_queue: queue.Queue = queue.Queue()
        self.tree_item_ids: dict[int, str] = {}
        self._poll_after_id: Optional[str] = None
        self._closing = False
        self._current_page = "overview"

        # UI Preferences, Theme, Fonts & Animation Engine
        self.prefs: UiPreferences = load_ui_preferences()
        self.tokens: ThemeTokens = get_theme_tokens(self.prefs.theme_mode, self.prefs.accent)
        self.fonts: FontPalette = resolve_fonts(self.root)
        self.style = ttk.Style(self.root)
        self.anim = AnimationEngine(self.root, enabled=self.prefs.animations_enabled)
        self.anim_enabled_var = tk.BooleanVar(value=self.prefs.animations_enabled)

        # Business logic Tk variables (kept identical to original contract)
        self.pack_path_var = tk.StringVar(value=initial_pack or "")
        self.mc_dir_var = tk.StringVar(value=initial_mc_dir or str(default_minecraft_dir()))
        self.cf_api_key_var = tk.StringVar(value=os.environ.get("CURSEFORGE_API_KEY", ""))

        self.opt_mods = tk.BooleanVar(value=True)
        self.opt_resourcepacks = tk.BooleanVar(value=True)
        self.opt_shaderpacks = tk.BooleanVar(value=True)
        self.opt_other = tk.BooleanVar(value=True)
        self.opt_overrides = tk.BooleanVar(value=True)
        self.opt_overwrite_overrides = tk.BooleanVar(value=False)
        self.opt_skip_existing = tk.BooleanVar(value=True)
        self.opt_workers = tk.IntVar(value=6)
        self.launcher_var = tk.StringVar(value=LauncherType.AUTO.label_vi)

        self.search_var = tk.StringVar(value="")
        self.filter_cat_var = tk.StringVar(value="Tất cả")
        self.filter_status_var = tk.StringVar(value="Tất cả")

        self.info_title_var = tk.StringVar(value="Chưa chọn file modpack")
        self.info_meta_var = tk.StringVar(value="Hỗ trợ định dạng CurseForge (.zip) và Modrinth (.mrpack)")
        self.info_overrides_var = tk.StringVar(value="Chọn một file modpack bên dưới để xem chi tiết và bắt đầu cài đặt.")
        self.progress_text_var = tk.StringVar(value="Sẵn sàng")
        self.mods_stats_var = tk.StringVar(value="Chưa có modpack nào được mở.")

        self.loader_summary_title_var = tk.StringVar(value="Chưa có thông tin Mod Loader")
        self.loader_summary_sub_var = tk.StringVar(value="Hãy mở một file modpack để tự động phát hiện phiên bản Minecraft và Loader.")

        self.kpi_total_var = tk.StringVar(value="0")
        self.kpi_selected_var = tk.StringVar(value="0")
        self.kpi_overrides_var = tk.StringVar(value="0")

        # Track themed elements for clean live Light/Dark updates
        self._pages: dict[str, tk.Frame] = {}
        self._scroll_pages: list[ScrollableSettingsPage] = []
        self._cards: list[FluentCard] = []
        self._row_cards: list[SettingsRowCard] = []
        self._expanders: list[SettingsExpander] = []
        self._buttons: list[FluentButton] = []
        self._toggles: list[FluentToggleSwitch] = []
        self._entries: list[FluentEntry] = []
        self._steppers: list[FluentStepper] = []
        self._badges: list[FluentBadge] = []
        self._section_labels: list[tk.Label] = []
        self._page_titles: list[tk.Label] = []
        self._page_subtitles: list[tk.Label] = []
        self._bg_frames: list[tk.Frame] = []
        self._card_labels: list[tuple[tk.Label, str, str, int]] = []  # (label, kind, role, size)
        self._preview_cards: dict[ThemeMode, ThemePreviewCard] = {}
        self._accent_swatches: dict[AccentPreset, AccentSwatchButton] = {}
        self._log_count = 0

        configure_ttk_styles(self.style, self.root, self.tokens, self.fonts)
        self._build_ui()
        self._apply_theme(animated=False)
        self._bind_shortcuts()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.bind("<Destroy>", self._on_root_destroy, add="+")
        self._schedule_poll()

        if initial_pack and Path(initial_pack).is_file():
            self._load_pack(initial_pack)

    # ------------------------------------------------------------------
    # Theme registration helpers
    # ------------------------------------------------------------------
    def _reg_btn(self, btn: FluentButton) -> FluentButton:
        self._buttons.append(btn)
        return btn

    def _reg_card(self, card: FluentCard) -> FluentCard:
        self._cards.append(card)
        return card

    def _reg_row(self, row: SettingsRowCard) -> SettingsRowCard:
        self._row_cards.append(row)
        return row

    def _reg_toggle(self, tgl: FluentToggleSwitch) -> FluentToggleSwitch:
        self._toggles.append(tgl)
        return tgl

    def _reg_entry(self, ent: FluentEntry) -> FluentEntry:
        self._entries.append(ent)
        return ent

    def _reg_badge(self, badge: FluentBadge) -> FluentBadge:
        self._badges.append(badge)
        return badge

    def _make_page_header(self, parent: tk.Misc, title: str, subtitle: str) -> tk.Frame:
        hdr = tk.Frame(parent, bg=self.tokens.bg_content)
        self._bg_frames.append(hdr)
        lbl_t = tk.Label(
            hdr,
            text=title,
            font=self.fonts.spec("display", 20, bold=True),
            bg=self.tokens.bg_content,
            fg=self.tokens.text_primary,
            anchor="w",
        )
        lbl_t.pack(fill=tk.X)
        self._page_titles.append(lbl_t)

        lbl_s = tk.Label(
            hdr,
            text=subtitle,
            font=self.fonts.spec("text", 9),
            bg=self.tokens.bg_content,
            fg=self.tokens.text_secondary,
            anchor="w",
        )
        lbl_s.pack(fill=tk.X, pady=(2, 0))
        self._page_subtitles.append(lbl_s)
        return hdr

    def _make_section_label(self, parent: tk.Misc, text: str) -> tk.Label:
        lbl = tk.Label(
            parent,
            text=text,
            font=self.fonts.spec("semibold", 10),
            bg=self.tokens.bg_content,
            fg=self.tokens.text_primary,
            anchor="w",
        )
        self._section_labels.append(lbl)
        return lbl

    # ------------------------------------------------------------------
    # Build Shell & Pages
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.root.configure(bg=self.tokens.bg_shell)

        self.shell = tk.Frame(self.root, bg=self.tokens.bg_shell)
        self.shell.pack(fill=tk.BOTH, expand=True)

        # Left NavigationView sidebar
        self.sidebar = FluentNavSidebar(
            self.shell,
            tokens=self.tokens,
            fonts=self.fonts,
            anim=self.anim,
            items=_NAV_ITEMS,
            footer_item=_FOOTER_ITEM,
            search_var=self.search_var,
            on_select=self._navigate,
            on_toggle_theme=self._quick_toggle_theme,
            on_search_submit=lambda: self._navigate("mods"),
            width=256,
        )
        self.sidebar.pack(side=tk.LEFT, fill=tk.Y)

        # Crisp 1px vertical separator
        self.shell_divider = tk.Frame(self.shell, width=1, bg=self.tokens.divider)
        self.shell_divider.pack(side=tk.LEFT, fill=tk.Y)

        # Right column: content stage + persistent footer bar
        self.right_col = tk.Frame(self.shell, bg=self.tokens.bg_content)
        self.right_col.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.content_stage = tk.Frame(self.right_col, bg=self.tokens.bg_content)
        self.content_stage.pack(fill=tk.BOTH, expand=True)

        # Build all 6 Settings pages
        self._build_overview_page()
        self._build_mods_page()
        self._build_options_page()
        self._build_loader_page()
        self._build_logs_page()
        self._build_appearance_page()

        # Floating toast notification overlay on content_stage
        self.toast = FluentToast(self.content_stage, self.tokens, self.fonts, self.anim)

        # Persistent Action & Progress Footer Bar
        self._build_footer_bar()

        # Show initial page
        self._pages["overview"].place(relx=0.0, rely=0.0, relwidth=1.0, relheight=1.0)
        self.sidebar.set_active("overview", animate=False)

        # React to search variable changes
        self.search_var.trace_add("write", lambda *_: self._refresh_tree())

    def _build_overview_page(self) -> None:
        page = ScrollableSettingsPage(self.content_stage, self.tokens)
        self._scroll_pages.append(page)
        self._pages["overview"] = page

        wrap = tk.Frame(page.inner, bg=self.tokens.bg_content)
        wrap.pack(fill=tk.BOTH, expand=True, padx=28, pady=(22, 24))
        self._bg_frames.append(wrap)

        hdr = self._make_page_header(
            wrap, "Tổng quan", "Quản lý modpack Minecraft CurseForge (.zip) & Modrinth (.mrpack)"
        )
        hdr.pack(fill=tk.X, pady=(0, 16))

        # --- Hero Modpack Card ---
        hero = self._reg_card(FluentCard(wrap, self.tokens, self.anim, radius=10, pad_x=20, pad_y=18))
        hero.pack(fill=tk.X, pady=(0, 16))

        hero_top = tk.Frame(hero.body, bg=self.tokens.bg_card)
        hero_top.pack(fill=tk.X)
        self._hero_frames: list[tk.Frame] = [hero_top]

        self.hero_emblem = tk.Canvas(hero_top, width=64, height=64, bg=self.tokens.bg_card, highlightthickness=0, bd=0)
        self.hero_emblem.pack(side=tk.LEFT, padx=(0, 16))
        draw_app_emblem(self.hero_emblem, 32, 32, 58, self.tokens)

        hero_info = tk.Frame(hero_top, bg=self.tokens.bg_card)
        hero_info.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._hero_frames.append(hero_info)

        lbl_title = tk.Label(
            hero_info,
            textvariable=self.info_title_var,
            font=self.fonts.spec("display", 14, bold=True),
            bg=self.tokens.bg_card,
            fg=self.tokens.text_primary,
            anchor="w",
        )
        lbl_title.pack(fill=tk.X)
        self._card_labels.append((lbl_title, "display", "primary", 14))

        lbl_meta = tk.Label(
            hero_info,
            textvariable=self.info_meta_var,
            font=self.fonts.spec("text", 9),
            bg=self.tokens.bg_card,
            fg=self.tokens.text_secondary,
            anchor="w",
        )
        lbl_meta.pack(fill=tk.X, pady=(3, 0))
        self._card_labels.append((lbl_meta, "text", "secondary", 9))

        self.badge_row = tk.Frame(hero_info, bg=self.tokens.bg_card)
        self.badge_row.pack(fill=tk.X, pady=(8, 0))
        self._hero_frames.append(self.badge_row)

        self.badge_format = self._reg_badge(FluentBadge(self.badge_row, "Chưa tải", self.tokens, self.fonts, "neutral"))
        self.badge_format.pack(side=tk.LEFT, padx=(0, 6))
        self.badge_mc = self._reg_badge(FluentBadge(self.badge_row, "MC: —", self.tokens, self.fonts, "neutral"))
        self.badge_mc.pack(side=tk.LEFT, padx=(0, 6))
        self.badge_loader = self._reg_badge(FluentBadge(self.badge_row, "Loader: —", self.tokens, self.fonts, "accent"))
        self.badge_loader.pack(side=tk.LEFT, padx=(0, 6))
        self.badge_ram = self._reg_badge(FluentBadge(self.badge_row, "RAM: —", self.tokens, self.fonts, "neutral"))
        self.badge_ram.pack(side=tk.LEFT)

        # KPI strip on the right side of Hero
        kpi_box = tk.Frame(hero_top, bg=self.tokens.bg_card)
        kpi_box.pack(side=tk.RIGHT, padx=(16, 0))
        self._hero_frames.append(kpi_box)

        for idx, (var, caption) in enumerate(
            (
                (self.kpi_total_var, "Tổng tệp"),
                (self.kpi_selected_var, "Đang chọn"),
                (self.kpi_overrides_var, "Overrides"),
            )
        ):
            col = tk.Frame(kpi_box, bg=self.tokens.bg_card)
            col.grid(row=0, column=idx, padx=(14 if idx > 0 else 0, 0))
            self._hero_frames.append(col)
            v_lbl = tk.Label(
                col,
                textvariable=var,
                font=self.fonts.spec("display", 17, bold=True),
                bg=self.tokens.bg_card,
                fg=self.tokens.accent if idx == 1 else self.tokens.text_primary,
            )
            v_lbl.pack()
            self._card_labels.append((v_lbl, "display", "accent" if idx == 1 else "primary", 17))
            c_lbl = tk.Label(
                col,
                text=caption,
                font=self.fonts.spec("text", 8),
                bg=self.tokens.bg_card,
                fg=self.tokens.text_secondary,
            )
            c_lbl.pack()
            self._card_labels.append((c_lbl, "text", "secondary", 8))

        hero_div = tk.Frame(hero.body, height=1, bg=self.tokens.divider)
        hero_div.pack(fill=tk.X, pady=(14, 10))
        self._hero_div = hero_div

        lbl_ov = tk.Label(
            hero.body,
            textvariable=self.info_overrides_var,
            font=self.fonts.spec("text", 9),
            bg=self.tokens.bg_card,
            fg=self.tokens.text_secondary,
            anchor="w",
            wraplength=700,
            justify=tk.LEFT,
        )
        lbl_ov.pack(fill=tk.X)
        self._card_labels.append((lbl_ov, "text", "secondary", 9))

        # --- Quick Setup Section ---
        self._make_section_label(wrap, "Thiết lập nhanh").pack(fill=tk.X, pady=(4, 8))

        pack_row = self._reg_row(
            SettingsRowCard(
                wrap,
                title="File Modpack nguồn",
                subtitle="Chọn gói CurseForge (.zip) hoặc Modrinth (.mrpack) để đọc danh sách",
                icon="package",
                tokens=self.tokens,
                fonts=self.fonts,
                anim=self.anim,
            )
        )
        pack_row.pack(fill=tk.X, pady=(0, 6))
        self._reg_btn(
            FluentButton(
                pack_row.right_frame,
                "Chọn file...",
                self._browse_pack,
                self.tokens,
                self.fonts,
                self.anim,
                variant="accent",
                icon="file",
            )
        ).pack(side=tk.LEFT)

        pack_entry_wrap = tk.Frame(pack_row.text_frame, bg=self.tokens.bg_card)
        pack_entry_wrap.pack(fill=tk.X, pady=(8, 0))
        self._hero_frames.append(pack_entry_wrap)
        self._reg_entry(
            FluentEntry(
                pack_entry_wrap,
                self.pack_path_var,
                self.tokens,
                self.fonts,
                placeholder="Đường dẫn tới file .zip hoặc .mrpack...",
                height=32,
            )
        ).pack(fill=tk.X)

        mc_row = self._reg_row(
            SettingsRowCard(
                wrap,
                title="Thư mục .minecraft đích",
                subtitle="Tự động ánh xạ mods/, resourcepacks/, shaderpacks/, datapacks/ và overrides/",
                icon="folder",
                tokens=self.tokens,
                fonts=self.fonts,
                anim=self.anim,
            )
        )
        mc_row.pack(fill=tk.X, pady=(0, 16))
        self._reg_btn(
            FluentButton(
                mc_row.right_frame,
                "Chọn thư mục...",
                self._browse_mc_dir,
                self.tokens,
                self.fonts,
                self.anim,
                variant="standard",
                icon="folder",
            )
        ).pack(side=tk.LEFT)
        self._reg_btn(
            FluentButton(
                mc_row.right_frame,
                "Mở",
                self._open_mc_dir,
                self.tokens,
                self.fonts,
                self.anim,
                variant="subtle",
                icon="external",
                padx=10,
            )
        ).pack(side=tk.LEFT, padx=(6, 0))

        mc_entry_wrap = tk.Frame(mc_row.text_frame, bg=self.tokens.bg_card)
        mc_entry_wrap.pack(fill=tk.X, pady=(8, 0))
        self._hero_frames.append(mc_entry_wrap)
        self._reg_entry(
            FluentEntry(
                mc_entry_wrap,
                self.mc_dir_var,
                self.tokens,
                self.fonts,
                placeholder="Đường dẫn thư mục .minecraft...",
                height=32,
            )
        ).pack(fill=tk.X)

        # --- Navigation Shortcuts Section ---
        self._make_section_label(wrap, "Truy cập nhanh").pack(fill=tk.X, pady=(0, 8))

        shortcuts = [
            (
                "mods",
                "Danh sách Mods & Tài nguyên",
                "Tìm kiếm, lọc theo loại/trạng thái, bật tắt từng mod hoặc chuyển chế độ Server/LAN",
                "mods",
            ),
            (
                "options",
                "Tùy chọn tải xuống & Giải nén",
                "Chọn thành phần cần tải, quản lý overrides, số luồng tải và CurseForge API Key",
                "settings",
            ),
            (
                "loader",
                "Mod Loader & Hồ sơ Launcher",
                "Tải bộ cài Forge / Fabric / NeoForge / Quilt và tạo profile tự động",
                "loader",
            ),
        ]
        for key, title, sub, icon in shortcuts:
            card = self._reg_row(
                SettingsRowCard(
                    wrap,
                    title=title,
                    subtitle=sub,
                    icon=icon,
                    tokens=self.tokens,
                    fonts=self.fonts,
                    anim=self.anim,
                    interactive=True,
                    command=lambda k=key: self._navigate(k),
                )
            )
            card.pack(fill=tk.X, pady=(0, 6))
            chev = tk.Label(
                card.right_frame,
                text=FluentIcons.get("chevron_right", self.fonts),
                font=FluentIcons.font(self.fonts, 11),
                bg=self.tokens.bg_card,
                fg=self.tokens.text_secondary,
            )
            chev.pack(side=tk.RIGHT)
            self._card_labels.append((chev, "icon", "secondary", 11))
            card.bind_click_recursive(chev)

    def _build_mods_page(self) -> None:
        page = tk.Frame(self.content_stage, bg=self.tokens.bg_content)
        self._bg_frames.append(page)
        self._pages["mods"] = page

        wrap = tk.Frame(page, bg=self.tokens.bg_content)
        wrap.pack(fill=tk.BOTH, expand=True, padx=28, pady=(22, 16))
        self._bg_frames.append(wrap)

        hdr = self._make_page_header(
            wrap,
            "Danh sách Mods",
            "Nhấp cột Chọn hoặc nhấn phím Space để bật/tắt; nhấp đúp để mở liên kết tải",
        )
        hdr.pack(fill=tk.X, pady=(0, 10))

        self.mods_stats_label = tk.Label(
            wrap,
            textvariable=self.mods_stats_var,
            font=self.fonts.spec("semibold", 9),
            bg=self.tokens.bg_content,
            fg=self.tokens.accent,
            anchor="w",
        )
        self.mods_stats_label.pack(fill=tk.X, pady=(0, 8))

        # Fluent Toolbar Card
        toolbar = self._reg_card(FluentCard(wrap, self.tokens, None, radius=8, pad_x=12, pad_y=10))
        toolbar.pack(fill=tk.X, pady=(0, 10))

        row1 = tk.Frame(toolbar.body, bg=self.tokens.bg_card)
        row1.pack(fill=tk.X)
        self._hero_frames.append(row1)

        self.mods_search_entry = self._reg_entry(
            FluentEntry(
                row1,
                self.search_var,
                self.tokens,
                self.fonts,
                placeholder="Tìm theo tên mod hoặc đường dẫn...",
                icon="search",
                height=32,
                width=260,
            )
        )
        self.mods_search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10))

        lbl_cat = tk.Label(row1, text="Loại:", font=self.fonts.spec("text", 9), bg=self.tokens.bg_card, fg=self.tokens.text_secondary)
        lbl_cat.pack(side=tk.LEFT)
        self._card_labels.append((lbl_cat, "text", "secondary", 9))
        cat_cb = ttk.Combobox(
            row1,
            textvariable=self.filter_cat_var,
            values=("Tất cả", "Mod", "Resource Pack", "Shader Pack", "Data Pack", "World / Save", "Khác"),
            state="readonly",
            style="Fluent.TCombobox",
            width=14,
        )
        cat_cb.pack(side=tk.LEFT, padx=(6, 12))
        cat_cb.bind("<<ComboboxSelected>>", lambda _e: self._refresh_tree())

        lbl_st = tk.Label(row1, text="Trạng thái:", font=self.fonts.spec("text", 9), bg=self.tokens.bg_card, fg=self.tokens.text_secondary)
        lbl_st.pack(side=tk.LEFT)
        self._card_labels.append((lbl_st, "text", "secondary", 9))
        st_cb = ttk.Combobox(
            row1,
            textvariable=self.filter_status_var,
            values=("Tất cả", "Đã chọn", "Bỏ chọn", "Hoàn tất", "Cần tải thủ công"),
            state="readonly",
            style="Fluent.TCombobox",
            width=15,
        )
        st_cb.pack(side=tk.LEFT, padx=(6, 0))
        st_cb.bind("<<ComboboxSelected>>", lambda _e: self._refresh_tree())

        row2 = tk.Frame(toolbar.body, bg=self.tokens.bg_card)
        row2.pack(fill=tk.X, pady=(8, 0))
        self._hero_frames.append(row2)

        self._reg_btn(
            FluentButton(
                row2,
                "Chọn tất cả",
                lambda: self._set_visible_selected(True),
                self.tokens,
                self.fonts,
                self.anim,
                variant="standard",
                icon="check",
                height=30,
                padx=10,
            )
        ).pack(side=tk.LEFT, padx=(0, 6))
        self._reg_btn(
            FluentButton(
                row2,
                "Bỏ chọn tất cả",
                lambda: self._set_visible_selected(False),
                self.tokens,
                self.fonts,
                self.anim,
                variant="standard",
                height=30,
                padx=10,
            )
        ).pack(side=tk.LEFT, padx=(0, 6))
        self._reg_btn(
            FluentButton(
                row2,
                "Chế độ Server/LAN",
                self._apply_server_mode,
                self.tokens,
                self.fonts,
                self.anim,
                variant="standard",
                icon="server",
                height=30,
                padx=10,
            )
        ).pack(side=tk.LEFT)
        self._reg_btn(
            FluentButton(
                row2,
                "Xuất danh sách",
                self._export_list,
                self.tokens,
                self.fonts,
                self.anim,
                variant="standard",
                icon="export",
                height=30,
                padx=12,
            )
        ).pack(side=tk.RIGHT)

        # Treeview Table Card
        table_card = self._reg_card(FluentCard(wrap, self.tokens, None, radius=8, pad_x=2, pad_y=2))
        table_card.pack(fill=tk.BOTH, expand=True)

        self.tree_box = tk.Frame(table_card.body, bg=self.tokens.bg_card)
        self.tree_box.pack(fill=tk.BOTH, expand=True)
        self._hero_frames.append(self.tree_box)

        cols = ("sel", "idx", "name", "category", "rel_path", "size", "status")
        self.tree = ttk.Treeview(
            self.tree_box,
            columns=cols,
            show="headings",
            selectmode="browse",
            style="Fluent.Treeview",
        )
        self.tree.heading("sel", text="Chọn")
        self.tree.heading("idx", text="#")
        self.tree.heading("name", text="Tên")
        self.tree.heading("category", text="Loại")
        self.tree.heading("rel_path", text="Thư mục đích (.minecraft/...)")
        self.tree.heading("size", text="Kích thước")
        self.tree.heading("status", text="Trạng thái")

        self.tree.column("sel", width=48, anchor=tk.CENTER, stretch=False)
        self.tree.column("idx", width=44, anchor=tk.CENTER, stretch=False)
        self.tree.column("name", width=230, anchor=tk.W)
        self.tree.column("category", width=112, anchor=tk.CENTER, stretch=False)
        self.tree.column("rel_path", width=260, anchor=tk.W)
        self.tree.column("size", width=84, anchor=tk.E, stretch=False)
        self.tree.column("status", width=140, anchor=tk.CENTER, stretch=False)

        self.tree_vsb = ttk.Scrollbar(
            self.tree_box,
            orient=tk.VERTICAL,
            style="Fluent.Vertical.TScrollbar",
            command=self.tree.yview,
        )
        self.tree.configure(yscrollcommand=self.tree_vsb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree_vsb.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<space>", self._on_tree_space)
        self.tree.bind("<Double-1>", self._on_tree_double_click)

        # Empty State overlay inside table card
        self.empty_state = tk.Frame(table_card.body, bg=self.tokens.bg_card)
        self._hero_frames.append(self.empty_state)
        es_icon = tk.Label(
            self.empty_state,
            text=FluentIcons.get("package", self.fonts),
            font=FluentIcons.font(self.fonts, 28),
            bg=self.tokens.bg_card,
            fg=self.tokens.text_secondary,
        )
        es_icon.pack(pady=(0, 8))
        self._card_labels.append((es_icon, "icon", "secondary", 28))
        es_title = tk.Label(
            self.empty_state,
            text="Chưa có modpack nào được mở",
            font=self.fonts.spec("semibold", 12),
            bg=self.tokens.bg_card,
            fg=self.tokens.text_primary,
        )
        es_title.pack()
        self._card_labels.append((es_title, "semibold", "primary", 12))
        es_sub = tk.Label(
            self.empty_state,
            text="Chọn một file CurseForge (.zip) hoặc Modrinth (.mrpack) để xem toàn bộ danh sách mod.",
            font=self.fonts.spec("text", 9),
            bg=self.tokens.bg_card,
            fg=self.tokens.text_secondary,
        )
        es_sub.pack(pady=(4, 14))
        self._card_labels.append((es_sub, "text", "secondary", 9))
        self._reg_btn(
            FluentButton(
                self.empty_state,
                "Chọn file modpack...",
                self._browse_pack,
                self.tokens,
                self.fonts,
                self.anim,
                variant="accent",
                icon="file",
            )
        ).pack()
        self._update_empty_state()

    def _build_options_page(self) -> None:
        page = ScrollableSettingsPage(self.content_stage, self.tokens)
        self._scroll_pages.append(page)
        self._pages["options"] = page

        wrap = tk.Frame(page.inner, bg=self.tokens.bg_content)
        wrap.pack(fill=tk.BOTH, expand=True, padx=28, pady=(22, 24))
        self._bg_frames.append(wrap)

        self._make_page_header(
            wrap, "Tùy chọn cài đặt", "Cấu hình thành phần tải xuống, giải nén overrides và kết nối mạng"
        ).pack(fill=tk.X, pady=(0, 16))

        self._make_section_label(wrap, "Thành phần tải xuống").pack(fill=tk.X, pady=(0, 8))

        content_items = [
            ("Mods (mods/)", "Tải toàn bộ file .jar của các mod được chọn trong modpack", "cube", self.opt_mods),
            ("Resource Packs (resourcepacks/)", "Gói tài nguyên, âm thanh, giao diện và kết cấu", "resource", self.opt_resourcepacks),
            ("Shader Packs (shaderpacks/)", "Gói đổ bóng và hiệu ứng ánh sáng", "shader", self.opt_shaderpacks),
            ("Data Packs & Khác (datapacks/, saves/)", "Các gói dữ liệu thế giới hoặc bản đồ đi kèm", "datapack", self.opt_other),
        ]
        for title, sub, icon, var in content_items:
            row = self._reg_row(SettingsRowCard(wrap, title, sub, icon, self.tokens, self.fonts, self.anim))
            row.pack(fill=tk.X, pady=(0, 6))
            self._reg_toggle(FluentToggleSwitch(row.right_frame, var, self.tokens, self.fonts, self.anim)).pack(side=tk.RIGHT)

        self._make_section_label(wrap, "Giải nén & Tệp cục bộ").pack(fill=tk.X, pady=(16, 8))

        extract_items = [
            (
                "Giải nén thư mục Overrides",
                "Bao gồm config/, scripts/, options.txt và tài nguyên đi kèm bên trong archive",
                "override",
                self.opt_overrides,
            ),
            (
                "Ghi đè file Overrides đã có",
                "Thay thế các file cấu hình cũ nếu trùng đường dẫn trong .minecraft",
                "warning",
                self.opt_overwrite_overrides,
            ),
            (
                "Bỏ qua file đã tải",
                "Giữ lại file hợp lệ đã tồn tại để tăng tốc cài đặt và hỗ trợ tải tiếp",
                "shield",
                self.opt_skip_existing,
            ),
        ]
        for title, sub, icon, var in extract_items:
            row = self._reg_row(SettingsRowCard(wrap, title, sub, icon, self.tokens, self.fonts, self.anim))
            row.pack(fill=tk.X, pady=(0, 6))
            self._reg_toggle(FluentToggleSwitch(row.right_frame, var, self.tokens, self.fonts, self.anim)).pack(side=tk.RIGHT)

        self._make_section_label(wrap, "Hiệu năng & Kết nối").pack(fill=tk.X, pady=(16, 8))

        exp = SettingsExpander(
            wrap,
            title="Cài đặt nâng cao",
            subtitle="Điều chỉnh số luồng tải đồng thời và CurseForge API Key tùy chọn",
            icon="sliders",
            tokens=self.tokens,
            fonts=self.fonts,
            anim=self.anim,
            expanded=True,
        )
        exp.pack(fill=tk.X)
        self._expanders.append(exp)

        # Row 1 inside expander: Workers stepper
        w_row = tk.Frame(exp.content, bg=self.tokens.bg_card_secondary)
        w_row.pack(fill=tk.X, pady=(0, 12))
        self._exp_frames: list[tk.Frame] = [w_row]

        w_text = tk.Frame(w_row, bg=self.tokens.bg_card_secondary)
        w_text.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._exp_frames.append(w_text)
        w_t = tk.Label(w_text, text="Số luồng tải đồng thời (1–12)", font=self.fonts.spec("semibold", 9), bg=self.tokens.bg_card_secondary, fg=self.tokens.text_primary, anchor="w")
        w_t.pack(fill=tk.X)
        w_s = tk.Label(w_text, text="Khuyến nghị 6 luồng để cân bằng tốc độ và độ ổn định CDN", font=self.fonts.spec("text", 8), bg=self.tokens.bg_card_secondary, fg=self.tokens.text_secondary, anchor="w")
        w_s.pack(fill=tk.X, pady=(1, 0))
        self._exp_labels: list[tuple[tk.Label, str, str, int]] = [
            (w_t, "semibold", "primary", 9),
            (w_s, "text", "secondary", 8),
        ]

        stepper = FluentStepper(w_row, self.opt_workers, self.tokens, self.fonts, self.anim, min_val=1, max_val=12)
        stepper.pack(side=tk.RIGHT)
        self._steppers.append(stepper)

        exp_div = tk.Frame(exp.content, height=1, bg=self.tokens.divider)
        exp_div.pack(fill=tk.X, pady=(0, 12))
        self._exp_div = exp_div

        # Row 2 inside expander: CurseForge API Key
        k_row = tk.Frame(exp.content, bg=self.tokens.bg_card_secondary)
        k_row.pack(fill=tk.X)
        self._exp_frames.append(k_row)

        k_t = tk.Label(k_row, text="CurseForge API Key (tùy chọn)", font=self.fonts.spec("semibold", 9), bg=self.tokens.bg_card_secondary, fg=self.tokens.text_primary, anchor="w")
        k_t.pack(fill=tk.X)
        k_s = tk.Label(
            k_row,
            text="Không bắt buộc. Ứng dụng tự động dùng api.curse.tools & CDN dự phòng khi để trống.",
            font=self.fonts.spec("text", 8),
            bg=self.tokens.bg_card_secondary,
            fg=self.tokens.text_secondary,
            anchor="w",
        )
        k_s.pack(fill=tk.X, pady=(1, 8))
        self._exp_labels.extend([(k_t, "semibold", "primary", 9), (k_s, "text", "secondary", 8)])

        self._reg_entry(
            FluentEntry(
                k_row,
                self.cf_api_key_var,
                self.tokens,
                self.fonts,
                placeholder="Nhập API Key nếu bạn có...",
                icon="key",
                password=True,
                height=34,
            )
        ).pack(fill=tk.X)

    def _build_loader_page(self) -> None:
        page = ScrollableSettingsPage(self.content_stage, self.tokens)
        self._scroll_pages.append(page)
        self._pages["loader"] = page

        wrap = tk.Frame(page.inner, bg=self.tokens.bg_content)
        wrap.pack(fill=tk.BOTH, expand=True, padx=28, pady=(22, 24))
        self._bg_frames.append(wrap)

        self._make_page_header(
            wrap, "Mod Loader & Launcher", "Tải bộ cài Forge / Fabric / NeoForge / Quilt và tạo profile tự động"
        ).pack(fill=tk.X, pady=(0, 16))

        # Summary card
        sum_card = self._reg_card(FluentCard(wrap, self.tokens, None, radius=8, pad_x=18, pad_y=16))
        sum_card.pack(fill=tk.X, pady=(0, 16))

        s_icon = tk.Label(
            sum_card.body,
            text=FluentIcons.get("rocket", self.fonts),
            font=FluentIcons.font(self.fonts, 20),
            bg=self.tokens.bg_card,
            fg=self.tokens.accent,
        )
        s_icon.pack(side=tk.LEFT, padx=(0, 14))
        self._card_labels.append((s_icon, "icon", "accent", 20))

        s_text = tk.Frame(sum_card.body, bg=self.tokens.bg_card)
        s_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._hero_frames.append(s_text)

        st_lbl = tk.Label(
            s_text,
            textvariable=self.loader_summary_title_var,
            font=self.fonts.spec("semibold", 12),
            bg=self.tokens.bg_card,
            fg=self.tokens.text_primary,
            anchor="w",
        )
        st_lbl.pack(fill=tk.X)
        self._card_labels.append((st_lbl, "semibold", "primary", 12))

        ss_lbl = tk.Label(
            s_text,
            textvariable=self.loader_summary_sub_var,
            font=self.fonts.spec("text", 9),
            bg=self.tokens.bg_card,
            fg=self.tokens.text_secondary,
            anchor="w",
        )
        ss_lbl.pack(fill=tk.X, pady=(2, 0))
        self._card_labels.append((ss_lbl, "text", "secondary", 9))

        # Actions section
        self._make_section_label(wrap, "Cài đặt tự động").pack(fill=tk.X, pady=(0, 8))

        loader_row = self._reg_row(
            SettingsRowCard(
                wrap,
                title="Tải & chạy bộ cài Mod Loader",
                subtitle="Lưu file .jar vào .minecraft/installers/ và hỗ trợ mở trực tiếp trình cài đặt",
                icon="download",
                tokens=self.tokens,
                fonts=self.fonts,
                anim=self.anim,
            )
        )
        loader_row.pack(fill=tk.X, pady=(0, 6))
        self.btn_loader = self._reg_btn(
            FluentButton(
                loader_row.right_frame,
                "Tải Mod Loader",
                self._download_and_run_loader,
                self.tokens,
                self.fonts,
                self.anim,
                variant="accent",
                icon="download",
            )
        )
        self.btn_loader.pack(side=tk.RIGHT)

        profile_row = self._reg_row(
            SettingsRowCard(
                wrap,
                title="Tạo hoặc cập nhật Profile Launcher",
                subtitle="Hỗ trợ Official Launcher, TLauncher, Prism Launcher/MultiMC (tự động sao lưu .bak)",
                icon="loader",
                tokens=self.tokens,
                fonts=self.fonts,
                anim=self.anim,
            )
        )
        profile_row.pack(fill=tk.X, pady=(0, 16))
        self.launcher_cb = ttk.Combobox(
            profile_row.right_frame,
            textvariable=self.launcher_var,
            values=[lt.label_vi for lt in LauncherType],
            state="readonly",
            style="Fluent.TCombobox",
            width=26,
        )
        self.launcher_cb.pack(side=tk.LEFT, padx=(0, 8))
        self.btn_profile = self._reg_btn(
            FluentButton(
                profile_row.right_frame,
                "Tạo Profile",
                self._create_profile,
                self.tokens,
                self.fonts,
                self.anim,
                variant="standard",
                icon="plus",
            )
        )
        self.btn_profile.pack(side=tk.LEFT)

        # Utilities section
        self._make_section_label(wrap, "Tiện ích bổ sung").pack(fill=tk.X, pady=(0, 8))

        srv_row = self._reg_row(
            SettingsRowCard(
                wrap,
                title="Chế độ Server / LAN",
                subtitle="Tự động bỏ chọn resource packs, shader packs và các mod thuần client",
                icon="server",
                tokens=self.tokens,
                fonts=self.fonts,
                anim=self.anim,
            )
        )
        srv_row.pack(fill=tk.X, pady=(0, 6))
        self._reg_btn(
            FluentButton(
                srv_row.right_frame,
                "Áp dụng bộ lọc",
                self._apply_server_mode,
                self.tokens,
                self.fonts,
                self.anim,
                variant="standard",
                icon="server",
            )
        ).pack(side=tk.RIGHT)

        exp_row = self._reg_row(
            SettingsRowCard(
                wrap,
                title="Xuất danh sách Mod",
                subtitle="Lưu báo cáo modpack kèm đường dẫn tải dưới dạng .html, .txt hoặc .csv",
                icon="export",
                tokens=self.tokens,
                fonts=self.fonts,
                anim=self.anim,
            )
        )
        exp_row.pack(fill=tk.X)
        self._reg_btn(
            FluentButton(
                exp_row.right_frame,
                "Xuất file...",
                self._export_list,
                self.tokens,
                self.fonts,
                self.anim,
                variant="standard",
                icon="export",
            )
        ).pack(side=tk.RIGHT)

    def _build_logs_page(self) -> None:
        page = tk.Frame(self.content_stage, bg=self.tokens.bg_content)
        self._bg_frames.append(page)
        self._pages["logs"] = page

        wrap = tk.Frame(page, bg=self.tokens.bg_content)
        wrap.pack(fill=tk.BOTH, expand=True, padx=28, pady=(22, 16))
        self._bg_frames.append(wrap)

        hdr_row = tk.Frame(wrap, bg=self.tokens.bg_content)
        hdr_row.pack(fill=tk.X, pady=(0, 12))
        self._bg_frames.append(hdr_row)

        hdr = self._make_page_header(
            hdr_row, "Nhật ký hoạt động", "Theo dõi tiến trình phân tích, tải xuống, giải nén và cảnh báo"
        )
        hdr.pack(side=tk.LEFT, fill=tk.X, expand=True)

        btn_grp = tk.Frame(hdr_row, bg=self.tokens.bg_content)
        btn_grp.pack(side=tk.RIGHT, anchor="s")
        self._bg_frames.append(btn_grp)

        self._reg_btn(
            FluentButton(
                btn_grp,
                "Sao chép",
                self._copy_logs,
                self.tokens,
                self.fonts,
                self.anim,
                variant="standard",
                icon="copy",
                height=32,
            )
        ).pack(side=tk.LEFT, padx=(0, 6))
        self._reg_btn(
            FluentButton(
                btn_grp,
                "Xóa nhật ký",
                self._clear_logs,
                self.tokens,
                self.fonts,
                self.anim,
                variant="standard",
                icon="trash",
                height=32,
            )
        ).pack(side=tk.LEFT)

        log_card = self._reg_card(FluentCard(wrap, self.tokens, None, radius=8, pad_x=10, pad_y=10))
        log_card.pack(fill=tk.BOTH, expand=True)

        self.log_text = tk.Text(
            log_card.body,
            wrap=tk.WORD,
            state=tk.DISABLED,
            bd=0,
            highlightthickness=0,
            relief="flat",
            font=self.fonts.spec("mono", 9),
            bg=self.tokens.bg_card,
            fg=self.tokens.text_primary,
            insertbackground=self.tokens.text_primary,
            selectbackground=self.tokens.accent,
            selectforeground=self.tokens.text_on_accent,
            padx=8,
            pady=6,
        )
        self.log_sb = ttk.Scrollbar(
            log_card.body,
            orient=tk.VERTICAL,
            style="Fluent.Vertical.TScrollbar",
            command=self.log_text.yview,
        )
        self.log_text.configure(yscrollcommand=self.log_sb.set)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.log_sb.pack(side=tk.RIGHT, fill=tk.Y)

    def _build_appearance_page(self) -> None:
        page = ScrollableSettingsPage(self.content_stage, self.tokens)
        self._scroll_pages.append(page)
        self._pages["appearance"] = page

        wrap = tk.Frame(page.inner, bg=self.tokens.bg_content)
        wrap.pack(fill=tk.BOTH, expand=True, padx=28, pady=(22, 24))
        self._bg_frames.append(wrap)

        self._make_page_header(
            wrap, "Cá nhân hóa", "Chọn chế độ Sáng/Tối, màu nhấn Windows 11 và hiệu ứng hoạt ảnh"
        ).pack(fill=tk.X, pady=(0, 16))

        # Theme mode selector cards
        self._make_section_label(wrap, "Chế độ màu giao diện").pack(fill=tk.X, pady=(0, 8))

        theme_card = self._reg_card(FluentCard(wrap, self.tokens, None, radius=8, pad_x=18, pad_y=16))
        theme_card.pack(fill=tk.X, pady=(0, 16))

        preview_row = tk.Frame(theme_card.body, bg=self.tokens.bg_card)
        preview_row.pack(anchor="w")
        self._hero_frames.append(preview_row)

        for mode in (ThemeMode.LIGHT, ThemeMode.DARK, ThemeMode.SYSTEM):
            pc = ThemePreviewCard(
                preview_row,
                mode=mode,
                tokens=self.tokens,
                fonts=self.fonts,
                anim=self.anim,
                selected=self.prefs.theme_mode == mode,
                on_select=self._set_theme_mode,
            )
            pc.pack(side=tk.LEFT, padx=(0, 14))
            self._preview_cards[mode] = pc

        # Accent color presets
        self._make_section_label(wrap, "Màu nhấn (Accent Color)").pack(fill=tk.X, pady=(0, 8))

        acc_card = self._reg_card(FluentCard(wrap, self.tokens, None, radius=8, pad_x=18, pad_y=14))
        acc_card.pack(fill=tk.X, pady=(0, 16))

        swatch_row = tk.Frame(acc_card.body, bg=self.tokens.bg_card)
        swatch_row.pack(fill=tk.X)
        self._hero_frames.append(swatch_row)

        for preset in AccentPreset:
            col = tk.Frame(swatch_row, bg=self.tokens.bg_card)
            col.pack(side=tk.LEFT, padx=(0, 22))
            self._hero_frames.append(col)
            sw = AccentSwatchButton(
                col,
                preset=preset,
                tokens=self.tokens,
                fonts=self.fonts,
                selected=self.prefs.accent == preset,
                on_select=self._set_accent_preset,
            )
            sw.pack()
            self._accent_swatches[preset] = sw
            name_lbl = tk.Label(
                col,
                text=preset.label_vi,
                font=self.fonts.spec("text", 8),
                bg=self.tokens.bg_card,
                fg=self.tokens.text_secondary,
            )
            name_lbl.pack(pady=(4, 0))
            self._card_labels.append((name_lbl, "text", "secondary", 8))

        # Animation toggle
        self._make_section_label(wrap, "Hiệu ứng & Chuyển động").pack(fill=tk.X, pady=(0, 8))

        anim_row = self._reg_row(
            SettingsRowCard(
                wrap,
                title="Hiệu ứng hoạt ảnh",
                subtitle="Bật chuyển cảnh mượt giữa các trang, chỉ báo trượt thanh bên, công tắc và thanh tiến trình",
                icon="sparkles",
                tokens=self.tokens,
                fonts=self.fonts,
                anim=self.anim,
            )
        )
        anim_row.pack(fill=tk.X, pady=(0, 16))
        self._reg_toggle(
            FluentToggleSwitch(
                anim_row.right_frame,
                self.anim_enabled_var,
                self.tokens,
                self.fonts,
                self.anim,
                on_change=self._set_animations_enabled,
            )
        ).pack(side=tk.RIGHT)

        # Keyboard shortcuts summary card
        self._make_section_label(wrap, "Phím tắt tiện ích").pack(fill=tk.X, pady=(0, 8))
        sc_card = self._reg_card(FluentCard(wrap, self.tokens, None, radius=8, pad_x=18, pad_y=12))
        sc_card.pack(fill=tk.X)
        sc_lines = [
            ("Ctrl + O", "Mở file modpack"),
            ("Ctrl + F", "Tìm kiếm nhanh trong danh sách Mods"),
            ("Ctrl + T", "Chuyển đổi nhanh chế độ Sáng / Tối"),
            ("Ctrl + 1..6", "Di chuyển giữa các trang cài đặt"),
        ]
        for idx, (k, desc) in enumerate(sc_lines):
            r = tk.Frame(sc_card.body, bg=self.tokens.bg_card)
            r.pack(fill=tk.X, pady=(0 if idx == 0 else 5, 0))
            self._hero_frames.append(r)
            kl = tk.Label(r, text=k, font=self.fonts.spec("mono", 9, bold=True), bg=self.tokens.bg_card, fg=self.tokens.accent, width=12, anchor="w")
            kl.pack(side=tk.LEFT)
            self._card_labels.append((kl, "mono", "accent", 9))
            dl = tk.Label(r, text=desc, font=self.fonts.spec("text", 9), bg=self.tokens.bg_card, fg=self.tokens.text_secondary, anchor="w")
            dl.pack(side=tk.LEFT)
            self._card_labels.append((dl, "text", "secondary", 9))

    def _build_footer_bar(self) -> None:
        self.footer_top_line = tk.Frame(self.right_col, height=1, bg=self.tokens.divider)
        self.footer_top_line.pack(fill=tk.X)

        self.footer = tk.Frame(self.right_col, bg=self.tokens.bg_footer)
        self.footer.pack(fill=tk.X)

        inner = tk.Frame(self.footer, bg=self.tokens.bg_footer)
        inner.pack(fill=tk.X, padx=24, pady=(10, 12))
        self._footer_frames: list[tk.Frame] = [self.footer, inner]

        self.progress_bar = FluentProgressBar(inner, self.tokens, self.anim, height=6)
        self.progress_bar.pack(fill=tk.X, pady=(0, 8))

        bar_row = tk.Frame(inner, bg=self.tokens.bg_footer)
        bar_row.pack(fill=tk.X)
        self._footer_frames.append(bar_row)

        left_status = tk.Frame(bar_row, bg=self.tokens.bg_footer)
        left_status.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._footer_frames.append(left_status)

        self.progress_ring = FluentProgressRing(left_status, self.tokens, self.anim, size=18)
        self.progress_ring.pack(side=tk.LEFT, padx=(0, 8))

        self.progress_label = tk.Label(
            left_status,
            textvariable=self.progress_text_var,
            font=self.fonts.spec("text", 9),
            bg=self.tokens.bg_footer,
            fg=self.tokens.text_secondary,
            anchor="w",
        )
        self.progress_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        btn_right = tk.Frame(bar_row, bg=self.tokens.bg_footer)
        btn_right.pack(side=tk.RIGHT)
        self._footer_frames.append(btn_right)

        self.btn_manual = self._reg_btn(
            FluentButton(
                btn_right,
                "Tải thủ công (0)",
                self._open_manual_links,
                self.tokens,
                self.fonts,
                self.anim,
                variant="standard",
                icon="external",
                state=tk.DISABLED,
                height=34,
            )
        )
        self.btn_manual.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_inspect = self._reg_btn(
            FluentButton(
                btn_right,
                "Phân tích",
                self._start_inspect,
                self.tokens,
                self.fonts,
                self.anim,
                variant="standard",
                icon="search",
                height=34,
            )
        )
        self.btn_inspect.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_install = self._reg_btn(
            FluentButton(
                btn_right,
                "Tải & Cài đặt",
                self._start_install,
                self.tokens,
                self.fonts,
                self.anim,
                variant="accent",
                icon="download",
                height=34,
                padx=16,
            )
        )
        self.btn_install.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_cancel = self._reg_btn(
            FluentButton(
                btn_right,
                "Dừng",
                self._cancel_task,
                self.tokens,
                self.fonts,
                self.anim,
                variant="danger",
                icon="stop",
                state=tk.DISABLED,
                height=34,
            )
        )
        self.btn_cancel.pack(side=tk.LEFT)

    # ------------------------------------------------------------------
    # Navigation, Theme & Keyboard Shortcuts
    # ------------------------------------------------------------------
    def _navigate(self, key: str) -> None:
        if key not in self._pages:
            return
        if key == self._current_page:
            return

        old_key = self._current_page
        self._current_page = key
        self.sidebar.set_active(key, animate=True)

        old_page = self._pages[old_key]
        new_page = self._pages[key]
        old_page.place_forget()

        if isinstance(new_page, ScrollableSettingsPage):
            new_page.reset_scroll()

        if self.anim.enabled:
            new_page.place(relx=0.0, rely=0.0, y=18, relwidth=1.0, relheight=1.0)
            new_page.lift()
            if hasattr(self, "toast") and self.toast._visible:
                tk.Widget.lift(self.toast)

            def _slide(p: float) -> None:
                y_off = int(round(18.0 * (1.0 - p)))
                new_page.place_configure(y=y_off)

            self.anim.animate("page_transition", 170, _slide, easing=ease_out_cubic)
        else:
            new_page.place(relx=0.0, rely=0.0, y=0, relwidth=1.0, relheight=1.0)
            if hasattr(self, "toast") and self.toast._visible:
                tk.Widget.lift(self.toast)

    def _quick_toggle_theme(self) -> None:
        new_mode = ThemeMode.LIGHT if self.tokens.is_dark else ThemeMode.DARK
        self._set_theme_mode(new_mode)

    def _set_theme_mode(self, mode: ThemeMode) -> None:
        self.prefs.theme_mode = mode
        save_ui_preferences(self.prefs)
        self._apply_theme(animated=True)
        self.toast.show(f"Đã chuyển sang giao diện: {mode.label_vi}", level="info", duration_ms=2200)

    def _set_accent_preset(self, preset: AccentPreset) -> None:
        self.prefs.accent = preset
        save_ui_preferences(self.prefs)
        self._apply_theme(animated=False)
        self.toast.show(f"Màu nhấn: {preset.label_vi}", level="info", duration_ms=2000)

    def _set_animations_enabled(self, enabled: bool) -> None:
        self.prefs.animations_enabled = enabled
        self.anim.enabled = enabled
        save_ui_preferences(self.prefs)
        self.toast.show(
            "Đã bật hiệu ứng hoạt ảnh" if enabled else "Đã tắt hiệu ứng hoạt ảnh",
            level="info",
            duration_ms=2000,
        )

    def _apply_theme(self, animated: bool = False) -> None:
        old_shell = self.tokens.bg_shell
        old_content = self.tokens.bg_content
        self.tokens = get_theme_tokens(self.prefs.theme_mode, self.prefs.accent)
        t = self.tokens
        f = self.fonts

        apply_windows_titlebar_theme(self.root, t)
        configure_ttk_styles(self.style, self.root, t, f)

        self.root.configure(bg=t.bg_shell)
        self.shell.configure(bg=t.bg_shell)
        self.shell_divider.configure(bg=t.divider)
        self.right_col.configure(bg=t.bg_content)
        self.content_stage.configure(bg=t.bg_content)

        for fr in self._bg_frames:
            fr.configure(bg=t.bg_content)
        for lbl in self._page_titles:
            lbl.configure(bg=t.bg_content, fg=t.text_primary, font=f.spec("display", 20, bold=True))
        for lbl in self._page_subtitles:
            lbl.configure(bg=t.bg_content, fg=t.text_secondary, font=f.spec("text", 9))
        for lbl in self._section_labels:
            lbl.configure(bg=t.bg_content, fg=t.text_primary, font=f.spec("semibold", 10))
        if hasattr(self, "mods_stats_label"):
            self.mods_stats_label.configure(bg=t.bg_content, fg=t.accent)

        for sp in self._scroll_pages:
            sp.apply_theme(t)
        for card in self._cards:
            card.apply_theme(t)
        for row in self._row_cards:
            row.apply_theme(t, f)
        for exp in self._expanders:
            exp.apply_theme(t, f)
        for btn in self._buttons:
            btn.apply_theme(t, f)
        for tgl in self._toggles:
            tgl.apply_theme(t, f)
        for ent in self._entries:
            ent.apply_theme(t, f)
        for st in self._steppers:
            st.apply_theme(t, f)
        for b in self._badges:
            b.apply_theme(t, f)

        for fr in self._hero_frames:
            fr.configure(bg=t.bg_card)
        if hasattr(self, "_hero_div"):
            self._hero_div.configure(bg=t.divider)
        if hasattr(self, "hero_emblem"):
            self.hero_emblem.delete("all")
            self.hero_emblem.configure(bg=t.bg_card)
            draw_app_emblem(self.hero_emblem, 32, 32, 58, t)

        for fr in self._exp_frames:
            fr.configure(bg=t.bg_card_secondary)
        if hasattr(self, "_exp_div"):
            self._exp_div.configure(bg=t.divider)
        for lbl, kind, role, size in self._exp_labels:
            fg = t.accent if role == "accent" else (t.text_secondary if role == "secondary" else t.text_primary)
            lbl.configure(bg=t.bg_card_secondary, fg=fg, font=f.spec(kind, size))

        for lbl, kind, role, size in self._card_labels:
            fg = t.accent if role == "accent" else (t.text_secondary if role == "secondary" else t.text_primary)
            font_val = FluentIcons.font(f, size) if kind == "icon" else f.spec(kind, size, bold=(kind == "display"))
            lbl.configure(bg=t.bg_card, fg=fg, font=font_val)

        for mode, pc in self._preview_cards.items():
            pc.set_selected(self.prefs.theme_mode == mode)
            pc.apply_theme(t, f)
        for preset, sw in self._accent_swatches.items():
            sw.set_selected(self.prefs.accent == preset)
            sw.apply_theme(t, f)

        # Footer
        self.footer_top_line.configure(bg=t.divider)
        for fr in self._footer_frames:
            fr.configure(bg=t.bg_footer)
        self.progress_bar.apply_theme(t)
        self.progress_ring.apply_theme(t)
        self.progress_label.configure(bg=t.bg_footer, fg=t.text_secondary, font=f.spec("text", 9))

        # Sidebar & Toast
        self.sidebar.apply_theme(t, f)
        self.toast.apply_theme(t, f)

        # Treeview tags
        self.tree.tag_configure("odd", background=t.bg_card, foreground=t.text_primary)
        self.tree.tag_configure("even", background=t.bg_table_alt, foreground=t.text_primary)
        self.tree.tag_configure("unselected", foreground=t.text_disabled)
        self.tree.tag_configure("status_done", foreground=t.success_fg)
        self.tree.tag_configure("status_manual", foreground=t.warning_fg)
        self.tree.tag_configure("status_error", foreground=t.danger_fg)
        self.tree.tag_configure("status_working", foreground=t.accent)

        # Log text tags
        self.log_text.configure(
            bg=t.bg_card,
            fg=t.text_primary,
            insertbackground=t.text_primary,
            selectbackground=t.accent,
            selectforeground=t.text_on_accent,
            font=f.spec("mono", 9),
        )
        self.log_text.tag_configure("time", foreground=t.text_secondary)
        self.log_text.tag_configure("info", foreground=t.text_primary)
        self.log_text.tag_configure("success", foreground=t.success_fg)
        self.log_text.tag_configure("warning", foreground=t.warning_fg)
        self.log_text.tag_configure("error", foreground=t.danger_fg)

        # Smooth cross-fade on top-level shell & stage when toggling Light/Dark
        if animated and self.anim.enabled and old_content != t.bg_content:
            def _fade(p: float) -> None:
                c_sh = lerp_color(old_shell, t.bg_shell, p)
                c_ct = lerp_color(old_content, t.bg_content, p)
                self.root.configure(bg=c_sh)
                self.shell.configure(bg=c_sh)
                self.content_stage.configure(bg=c_ct)

            self.anim.animate("theme_fade", 160, _fade, easing=ease_out_cubic)

    def _bind_shortcuts(self) -> None:
        self.root.bind("<Control-o>", lambda _e: self._browse_pack())
        self.root.bind("<Control-O>", lambda _e: self._browse_pack())
        self.root.bind("<Control-f>", self._focus_mods_search)
        self.root.bind("<Control-F>", self._focus_mods_search)
        self.root.bind("<Control-t>", lambda _e: self._quick_toggle_theme())
        self.root.bind("<Control-T>", lambda _e: self._quick_toggle_theme())
        self.root.bind_all("<MouseWheel>", self._on_mousewheel, add="+")

        page_keys = ["overview", "mods", "options", "loader", "logs", "appearance"]
        for i, key in enumerate(page_keys, start=1):
            self.root.bind(f"<Control-Key-{i}>", lambda _e, k=key: self._navigate(k))

    def _focus_mods_search(self, _e=None) -> None:
        self._navigate("mods")
        self.mods_search_entry.entry.focus_set()

    def _on_mousewheel(self, event) -> None:
        # Let Treeview and Text handle their own scrolling
        w = event.widget
        if isinstance(w, (ttk.Treeview, tk.Text)):
            return
        cur = self._pages.get(self._current_page)
        if isinstance(cur, ScrollableSettingsPage):
            delta = -1 if event.delta > 0 else 1
            cur.scroll_units(delta * 2)

    # ------------------------------------------------------------------
    # Actions & Business Logic (full parity with original GUI)
    # ------------------------------------------------------------------
    def _browse_pack(self) -> None:
        path = filedialog.askopenfilename(
            title="Chọn file modpack Minecraft",
            filetypes=[
                ("Minecraft Modpack", "*.zip *.mrpack"),
                ("CurseForge Modpack (*.zip)", "*.zip"),
                ("Modrinth Modpack (*.mrpack)", "*.mrpack"),
                ("Tất cả file", "*.*"),
            ],
        )
        if path:
            self.pack_path_var.set(path)
            self._load_pack(path)

    def _browse_mc_dir(self) -> None:
        current = self.mc_dir_var.get().strip() or str(default_minecraft_dir())
        initial = current if Path(current).exists() else str(Path.home())
        selected = filedialog.askdirectory(title="Chọn thư mục .minecraft (hoặc thư mục instance)", initialdir=initial)
        if selected:
            self.mc_dir_var.set(selected)
            self.toast.show("Đã cập nhật thư mục .minecraft", level="info", duration_ms=2000)

    def _open_mc_dir(self) -> None:
        target = Path(self.mc_dir_var.get().strip())
        if not target.exists():
            messagebox.showinfo("Thông báo", f"Thư mục chưa tồn tại:\n{target}")
            return
        if os.name == "nt":
            os.startfile(str(target))
        else:
            webbrowser.open(target.as_uri())

    def _load_pack(self, path: str) -> None:
        try:
            pack = parse_modpack(path)
        except Exception as exc:
            messagebox.showerror("Không thể đọc modpack", str(exc))
            return

        self.pack = pack
        self.manual_files = []
        self._update_manual_button()

        fmt_short = "CurseForge" if pack.pack_format == PackFormat.CURSEFORGE else "Modrinth"
        fmt_label = "CurseForge (.zip)" if pack.pack_format == PackFormat.CURSEFORGE else "Modrinth (.mrpack)"
        ver_str = f" v{pack.version}" if pack.version else ""
        author_str = f" — Tác giả: {pack.author}" if pack.author else ""
        self.info_title_var.set(f"{pack.name}{ver_str}")

        loaders = ", ".join(pack.mod_loaders) if pack.mod_loaders else "Không rõ"
        ram_str = f"{pack.recommended_ram_mb} MB" if pack.recommended_ram_mb else "—"
        self.info_meta_var.set(f"Định dạng: {fmt_label}{author_str}")

        self.badge_format.set_text(fmt_short, "neutral")
        self.badge_mc.set_text(f"MC {pack.mc_version or '?'}", "neutral")
        self.badge_loader.set_text(loaders if len(loaders) <= 22 else loaders[:21] + "\u2026", "accent")
        self.badge_ram.set_text(f"RAM {ram_str}", "success" if pack.recommended_ram_mb else "neutral")

        top_ov = ", ".join(f"{k} ({v})" for k, v in sorted(pack.overrides_summary.items())[:8])
        if len(pack.overrides_summary) > 8:
            top_ov += ", ..."
        self.info_overrides_var.set(
            f"File cần tải: {len(pack.files)} | File overrides đi kèm: {pack.overrides_file_count}"
            + (f" [{top_ov}]" if top_ov else "")
        )

        # Update Loader page summary
        spec = parse_loader_spec(pack.mod_loaders)
        if spec:
            self.loader_summary_title_var.set(f"{spec.kind.upper()} {spec.version} — Minecraft {pack.mc_version or '?'}")
            ram_note = f" | RAM khuyến nghị: {pack.recommended_ram_mb} MB" if pack.recommended_ram_mb else ""
            self.loader_summary_sub_var.set(f"Sẵn sàng tải bộ cài chính thức và tạo profile launcher.{ram_note}")
        else:
            self.loader_summary_title_var.set(f"Modpack: {pack.name} (chưa khai báo Loader)")
            self.loader_summary_sub_var.set(f"Phiên bản Minecraft: {pack.mc_version or '?'} — Loaders: {loaders}")

        self.sidebar.set_subtitle(f"{pack.name}{ver_str}")
        self.sidebar.set_badge("mods", str(len(pack.files)))
        self._update_kpis()
        self._refresh_tree()
        self._append_log(
            f"Đã mở modpack: {pack.name} ({len(pack.files)} file remote, {pack.overrides_file_count} overrides)."
        )
        self.toast.show(f"Đã mở {pack.name} ({len(pack.files)} tệp)", level="success")

    def _update_kpis(self) -> None:
        if not self.pack:
            self.kpi_total_var.set("0")
            self.kpi_selected_var.set("0")
            self.kpi_overrides_var.set("0")
            self.mods_stats_var.set("Chưa có modpack nào được mở.")
            return
        total = len(self.pack.files)
        selected = sum(1 for f in self.pack.files if f.selected)
        self.kpi_total_var.set(str(total))
        self.kpi_selected_var.set(str(selected))
        self.kpi_overrides_var.set(str(self.pack.overrides_file_count))
        visible = len(self.tree_item_ids)
        self.mods_stats_var.set(f"Hiển thị {visible}/{total} tệp  \u2022  Đã chọn: {selected}  \u2022  Overrides: {self.pack.overrides_file_count}")

    def _update_empty_state(self) -> None:
        if not hasattr(self, "empty_state"):
            return
        if self.pack is None:
            self.empty_state.place(relx=0.5, rely=0.5, anchor="center")
        else:
            self.empty_state.place_forget()

    def _matches_filter(self, entry: ModpackFile) -> bool:
        q = self.search_var.get().strip().lower()
        if q:
            haystack = f"{entry.display_name} {entry.file_name} {entry.rel_path}".lower()
            if q not in haystack:
                return False

        cat_filter = self.filter_cat_var.get()
        if cat_filter != "Tất cả":
            cat_label = entry.category.label_vi if entry.resolved else "?"
            if cat_label != cat_filter:
                return False

        st_filter = self.filter_status_var.get()
        if st_filter == "Đã chọn" and not entry.selected:
            return False
        if st_filter == "Bỏ chọn" and entry.selected:
            return False
        if st_filter == "Hoàn tất" and entry.status != "Hoàn tất":
            return False
        if st_filter == "Cần tải thủ công" and entry.status != "Cần tải thủ công":
            return False
        return True

    def _row_tags(self, row_pos: int, entry: ModpackFile) -> tuple[str, ...]:
        tags = ["even" if row_pos % 2 == 0 else "odd"]
        if not entry.selected:
            tags.append("unselected")
        elif entry.status == "Hoàn tất":
            tags.append("status_done")
        elif entry.status == "Cần tải thủ công":
            tags.append("status_manual")
        elif "Lỗi" in entry.status or "lỗi" in entry.status:
            tags.append("status_error")
        elif entry.status not in ("Chờ xử lý", "Bỏ qua"):
            tags.append("status_working")
        return tuple(tags)

    def _refresh_tree(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.tree_item_ids.clear()
        self._update_empty_state()
        if not self.pack:
            self._update_kpis()
            return
        row_pos = 0
        for idx, entry in enumerate(self.pack.files):
            if self._matches_filter(entry):
                item_id = self.tree.insert(
                    "",
                    tk.END,
                    values=self._row_values(idx, entry),
                    tags=self._row_tags(row_pos, entry),
                )
                self.tree_item_ids[idx] = item_id
                row_pos += 1
        self._update_kpis()

    def _row_values(self, idx: int, entry: ModpackFile) -> tuple:
        sel_mark = "\u2611" if entry.selected else "\u2610"
        cat_label = entry.category.label_vi if entry.resolved else "?"
        rel = entry.rel_path if entry.resolved else "(Nhấn Phân tích hoặc Tải)"
        return (sel_mark, idx + 1, entry.display_name, cat_label, rel, _format_size(entry.file_size), entry.status)

    def _toggle_index(self, idx: int) -> None:
        if not self.pack or not (0 <= idx < len(self.pack.files)):
            return
        entry = self.pack.files[idx]
        entry.selected = not entry.selected
        item_id = self.tree_item_ids.get(idx)
        if item_id:
            pos = self.tree.index(item_id)
            self.tree.item(item_id, values=self._row_values(idx, entry), tags=self._row_tags(pos, entry))
        self._update_kpis()

    def _on_tree_click(self, event) -> None:
        if not self.pack:
            return
        region = self.tree.identify_region(event.x, event.y)
        col = self.tree.identify_column(event.x)
        row_id = self.tree.identify_row(event.y)
        if region == "cell" and col == "#1" and row_id:
            values = self.tree.item(row_id, "values")
            if values:
                self._toggle_index(int(values[1]) - 1)

    def _on_tree_space(self, _event) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        values = self.tree.item(sel[0], "values")
        if values:
            self._toggle_index(int(values[1]) - 1)

    def _on_tree_double_click(self, event) -> None:
        if not self.pack:
            return
        if self.tree.identify_column(event.x) == "#1":
            return
        sel = self.tree.selection()
        if not sel:
            return
        values = self.tree.item(sel[0], "values")
        if not values:
            return
        idx = int(values[1]) - 1
        if 0 <= idx < len(self.pack.files):
            entry = self.pack.files[idx]
            url = entry.manual_url or (entry.download_urls[0] if entry.download_urls else None)
            if url:
                webbrowser.open(url)

    def _set_visible_selected(self, selected: bool) -> None:
        if not self.pack:
            return
        for idx in list(self.tree_item_ids.keys()):
            self.pack.files[idx].selected = selected
        self._refresh_tree()

    def _apply_server_mode(self) -> None:
        if not self._ensure_pack_loaded():
            return
        assert self.pack is not None
        deselected = apply_server_lan_filter(self.pack)
        self.opt_resourcepacks.set(False)
        self.opt_shaderpacks.set(False)
        self._refresh_tree()
        self._append_log(
            f"[Chế độ Server/LAN] Đã bỏ chọn {len(deselected)} mục thuần client "
            "(resource packs, shader packs, mod client-side)."
        )
        self.toast.show(f"Server/LAN: đã bỏ chọn {len(deselected)} mục client-only", level="success")
        messagebox.showinfo(
            "Chế độ Server / LAN",
            f"Đã tự động bỏ chọn {len(deselected)} mục thuần client.\n"
            "Mẹo: Bạn nên chạy 'Phân tích' trước khi bật chế độ này để nhận diện chính xác tên tất cả các mod.",
        )

    def _export_list(self) -> None:
        if not self._ensure_pack_loaded():
            return
        assert self.pack is not None
        out = filedialog.asksaveasfilename(
            title="Xuất danh sách Mod",
            initialfile=f"{self.pack.name}_modlist.html",
            defaultextension=".html",
            filetypes=[("HTML (.html)", "*.html"), ("Văn bản (.txt)", "*.txt"), ("CSV (.csv)", "*.csv")],
        )
        if not out:
            return
        saved = export_modlist(self.pack, Path(out))
        self._append_log(f"Đã xuất danh sách mod ra: {saved}")
        self.toast.show("Đã xuất danh sách mod thành công", level="success")
        messagebox.showinfo("Xuất danh sách", f"Đã lưu danh sách mod tại:\n{saved}")

    def _download_and_run_loader(self) -> None:
        if not self._ensure_pack_loaded():
            return
        assert self.pack is not None
        spec = parse_loader_spec(self.pack.mod_loaders)
        if not spec:
            messagebox.showwarning("Không có Mod Loader", "Modpack này không khai báo Forge/Fabric/NeoForge/Quilt.")
            return

        mc_dir = Path(self.mc_dir_var.get().strip() or str(default_minecraft_dir()))
        dest_dir = mc_dir / "installers"
        pack = self.pack

        def _task() -> None:
            try:
                jar_path, resolved_spec = download_loader_installer(
                    pack, dest_dir, on_log=lambda msg: self.ui_queue.put(("log", msg))
                )
                self.ui_queue.put(("loader_downloaded", jar_path, mc_dir, pack, resolved_spec))
            except Exception as exc:
                self.ui_queue.put(("error", str(exc)))

        self.progress_ring.set_running(True)
        self.progress_bar.set_active(True)
        self.progress_text_var.set(f"Đang tải bộ cài {spec.kind} ({spec.version})...")
        self._append_log(f"Bắt đầu tải bộ cài {spec.kind} ({spec.version})...")
        threading.Thread(target=_task, daemon=True).start()

    def _selected_launcher(self) -> LauncherType:
        label = self.launcher_var.get()
        for lt in LauncherType:
            if lt.label_vi == label:
                return lt
        return LauncherType.AUTO

    def _create_profile(self) -> None:
        if not self._ensure_pack_loaded():
            return
        assert self.pack is not None
        mc_dir = Path(self.mc_dir_var.get().strip() or str(default_minecraft_dir()))
        try:
            result = create_or_update_launcher_profile(
                self.pack, mc_dir, launcher=self._selected_launcher()
            )
            files_str = "\n".join(str(p) for p in result.files_written)
            ram_info = f"\n- RAM khuyến nghị: {self.pack.recommended_ram_mb} MB" if self.pack.recommended_ram_mb else ""
            self._append_log(
                f"Đã tạo/cập nhật profile [{result.launcher.label_vi}] '{result.profile_name}' "
                f"({result.version_id}) -> {', '.join(p.name for p in result.files_written)}"
            )
            self.toast.show(f"Đã tạo profile: {result.profile_name}", level="success")
            messagebox.showinfo(
                "Tạo Profile thành công",
                f"Launcher: {result.launcher.label_vi}\n"
                f"- Tên profile: {result.profile_name}\n"
                f"- Phiên bản: {result.version_id}{ram_info}\n\n"
                f"Đã ghi các file:\n{files_str}",
            )
        except Exception as exc:
            messagebox.showerror("Lỗi tạo Profile", str(exc))

    def _build_options(self) -> Optional[InstallOptions]:
        mc_dir_str = self.mc_dir_var.get().strip()
        if not mc_dir_str:
            messagebox.showwarning("Thiếu thư mục", "Vui lòng chọn thư mục .minecraft đích.")
            return None
        return InstallOptions(
            mc_dir=Path(mc_dir_str),
            include_mods=self.opt_mods.get(),
            include_resourcepacks=self.opt_resourcepacks.get(),
            include_shaderpacks=self.opt_shaderpacks.get(),
            include_other=self.opt_other.get(),
            extract_overrides=self.opt_overrides.get(),
            overwrite_overrides=self.opt_overwrite_overrides.get(),
            skip_existing=self.opt_skip_existing.get(),
            max_workers=max(1, min(12, self.opt_workers.get())),
            cf_api_key=self.cf_api_key_var.get().strip(),
        )

    def _set_running(self, running: bool) -> None:
        state = tk.DISABLED if running else tk.NORMAL
        self.btn_inspect.configure(state=state)
        self.btn_install.configure(state=state)
        self.btn_loader.configure(state=state)
        self.btn_profile.configure(state=state)
        self.btn_cancel.configure(state=tk.NORMAL if running else tk.DISABLED)
        self.progress_ring.set_running(running)
        self.progress_bar.set_active(running)

    def _update_manual_button(self) -> None:
        count = len(self.manual_files)
        self.btn_manual.configure(
            text=f"Tải thủ công ({count})",
            state=tk.NORMAL if count > 0 else tk.DISABLED,
        )

    def _start_inspect(self) -> None:
        if not self._ensure_pack_loaded():
            return
        assert self.pack is not None
        if self.pack.pack_format == PackFormat.MODRINTH:
            self._append_log("Modpack Modrinth đã có sẵn đầy đủ thông tin, không cần phân tích thêm.")
            self.toast.show("Modrinth đã có sẵn đầy đủ metadata", level="info")
            return

        self.cancel_event.clear()
        self.progress_bar.set_progress(0.0)
        self._set_running(True)

        api_key = self.cf_api_key_var.get().strip()
        workers = max(1, min(12, self.opt_workers.get()))
        pack = self.pack

        def _task() -> None:
            try:
                resolve_modpack_metadata(
                    pack,
                    cf_api_key=api_key,
                    max_workers=workers,
                    cancel_event=self.cancel_event,
                    on_progress=lambda phase, d, t: self.ui_queue.put(("progress", phase, d, t)),
                    on_file_update=lambda idx, entry: self.ui_queue.put(("file", idx, entry)),
                    on_log=lambda msg: self.ui_queue.put(("log", msg)),
                )
                self.ui_queue.put(("inspect_done",))
            except Exception as exc:
                self.ui_queue.put(("error", str(exc)))

        self.worker_thread = threading.Thread(target=_task, daemon=True)
        self.worker_thread.start()

    def _start_install(self) -> None:
        if not self._ensure_pack_loaded():
            return
        options = self._build_options()
        if options is None:
            return
        assert self.pack is not None

        self.cancel_event.clear()
        self.manual_files = []
        self._update_manual_button()
        self.progress_bar.set_progress(0.0)
        self._set_running(True)
        pack = self.pack

        def _task() -> None:
            try:
                summary = install_modpack(
                    pack,
                    options,
                    cancel_event=self.cancel_event,
                    on_progress=lambda phase, d, t: self.ui_queue.put(("progress", phase, d, t)),
                    on_file_update=lambda idx, entry: self.ui_queue.put(("file", idx, entry)),
                    on_log=lambda msg: self.ui_queue.put(("log", msg)),
                )
                self.ui_queue.put(("install_done", summary, options.mc_dir))
            except Exception as exc:
                self.ui_queue.put(("error", str(exc)))

        self.worker_thread = threading.Thread(target=_task, daemon=True)
        self.worker_thread.start()

    def _ensure_pack_loaded(self) -> bool:
        path = self.pack_path_var.get().strip()
        if not path:
            messagebox.showwarning("Chưa chọn file", "Vui lòng chọn file modpack (.zip hoặc .mrpack).")
            return False
        if self.pack is None or str(self.pack.archive_path) != path:
            self._load_pack(path)
        return self.pack is not None

    def _cancel_task(self) -> None:
        self.cancel_event.set()
        self._append_log("Đang dừng tác vụ...")
        self.btn_cancel.configure(state=tk.DISABLED)

    def _open_manual_links(self) -> None:
        if not self.manual_files:
            return
        mc_dir = Path(self.mc_dir_var.get().strip())
        lines = []
        for entry in self.manual_files:
            dest_dir = entry.target_path(mc_dir).parent
            lines.append(f"- {entry.display_name} -> đặt vào: {dest_dir}")
        msg = (
            f"Có {len(self.manual_files)} file cần tải thủ công (do tác giả CurseForge chặn tải tự động hoặc lỗi mạng).\n\n"
            + "\n".join(lines[:15])
            + ("\n..." if len(lines) > 15 else "")
            + "\n\nBạn có muốn mở các trang tải trong trình duyệt không?"
        )
        if messagebox.askyesno("Tải thủ công", msg):
            for entry in self.manual_files:
                if entry.manual_url:
                    webbrowser.open(entry.manual_url)

    def _append_log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        lower = msg.lower()
        tag = "info"
        if "[lỗi]" in lower or "error" in lower or "thất bại" in lower:
            tag = "error"
        elif "cảnh báo" in lower or "thủ công" in lower or "warning" in lower:
            tag = "warning"
        elif "hoàn tất" in lower or "thành công" in lower or "đã xuất" in lower or "đã tạo" in lower:
            tag = "success"

        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, f"[{ts}] ", "time")
        self.log_text.insert(tk.END, msg + "\n", tag)
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)
        self._log_count += 1
        self.sidebar.set_badge("logs", str(self._log_count))

    def _copy_logs(self) -> None:
        content = self.log_text.get("1.0", tk.END).strip()
        if not content:
            self.toast.show("Nhật ký hiện đang trống", level="warning", duration_ms=1800)
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(content)
        self.toast.show("Đã sao chép nhật ký vào clipboard", level="success", duration_ms=2000)

    def _clear_logs(self) -> None:
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.configure(state=tk.DISABLED)
        self._log_count = 0
        self.sidebar.set_badge("logs", "")

    # ------------------------------------------------------------------
    # Queue polling & Clean shutdown
    # ------------------------------------------------------------------
    def _schedule_poll(self) -> None:
        if self._closing:
            return
        try:
            self._poll_after_id = self.root.after(80, self._poll_queue)
        except tk.TclError:
            self._poll_after_id = None

    def _poll_queue(self) -> None:
        self._poll_after_id = None
        if self._closing:
            return
        try:
            while True:
                item = self.ui_queue.get_nowait()
                kind = item[0]
                if kind == "progress":
                    _, phase, done, total = item
                    frac = (done / total) if total > 0 else 1.0
                    pct = int(frac * 100)
                    self.progress_bar.set_progress(frac)
                    self.progress_text_var.set(f"{phase}: {done}/{total} ({pct}%)")
                elif kind == "file":
                    _, idx, entry = item
                    item_id = self.tree_item_ids.get(idx)
                    if item_id:
                        pos = self.tree.index(item_id)
                        self.tree.item(item_id, values=self._row_values(idx, entry), tags=self._row_tags(pos, entry))
                elif kind == "log":
                    self._append_log(item[1])
                elif kind == "loader_downloaded":
                    _, jar_path, mc_dir, pack, resolved_spec = item
                    self.progress_ring.set_running(False)
                    self.progress_bar.set_active(False)
                    self.progress_bar.set_progress(1.0)
                    self.progress_text_var.set("Đã tải xong bộ cài Mod Loader")
                    self.toast.show("Đã tải xong bộ cài Mod Loader", level="success")
                    if messagebox.askyesno(
                        "Đã tải Mod Loader",
                        f"Đã tải xong bộ cài:\n{jar_path}\n\nBạn có muốn chạy trình cài đặt ngay bây giờ không?",
                    ):
                        ok, msg = run_loader_installer(jar_path, mc_dir, pack, resolved_spec)
                        self._append_log(msg)
                        if ok:
                            messagebox.showinfo("Mod Loader", msg)
                        else:
                            messagebox.showwarning("Chạy Mod Loader", msg)
                elif kind == "inspect_done":
                    self._set_running(False)
                    self.progress_bar.set_progress(1.0)
                    self.progress_text_var.set("Đã phân tích xong danh sách!")
                    self._append_log("Phân tích hoàn tất. Bạn có thể lọc/chọn file và nhấn 'Tải & Cài đặt'.")
                    self.toast.show("Phân tích danh sách hoàn tất", level="success")
                elif kind == "install_done":
                    summary: DownloadSummary = item[1]
                    mc_dir: Path = item[2]
                    self._set_running(False)
                    self.manual_files = summary.manual_required
                    self._update_manual_button()
                    if summary.cancelled:
                        self.progress_text_var.set("Đã dừng theo yêu cầu")
                        self.toast.show("Đã dừng tác vụ theo yêu cầu", level="warning")
                    else:
                        self.progress_bar.set_progress(1.0)
                        self.progress_text_var.set("Hoàn tất cài đặt modpack!")
                        self.toast.show("Hoàn tất cài đặt modpack!", level="success")
                        loader_note = ""
                        if self.pack and (self.pack.mc_version or self.pack.mod_loaders):
                            loader_note = (
                                f"\n\nLưu ý: Hãy đảm bảo Launcher của bạn đang chạy đúng phiên bản "
                                f"Minecraft {self.pack.mc_version} ({', '.join(self.pack.mod_loaders)})."
                            )
                        manual_note = (
                            f"\n- Cần tải thủ công: {len(summary.manual_required)} file (nhấn nút 'Tải thủ công')"
                            if summary.manual_required
                            else ""
                        )
                        messagebox.showinfo(
                            "Hoàn tất",
                            f"Đã cài đặt modpack vào:\n{mc_dir}\n\n"
                            f"- Tải mới thành công: {summary.downloaded}\n"
                            f"- Đã có sẵn (bỏ qua): {summary.skipped}\n"
                            f"- Overrides đã giải nén: {summary.overrides_extracted} (bỏ qua {summary.overrides_skipped})"
                            f"{manual_note}{loader_note}",
                        )
                elif kind == "error":
                    self._set_running(False)
                    self.progress_text_var.set("Có lỗi xảy ra")
                    self._append_log(f"[LỖI] {item[1]}")
                    self.toast.show("Có lỗi xảy ra — xem Nhật ký", level="error")
                    messagebox.showerror("Lỗi", item[1])
        except queue.Empty:
            pass
        self._schedule_poll()

    def _cleanup(self) -> None:
        self._closing = True
        self.anim.cancel_all()
        if self._poll_after_id is not None:
            try:
                self.root.after_cancel(self._poll_after_id)
            except tk.TclError:
                pass
            self._poll_after_id = None

    def _on_root_destroy(self, event) -> None:
        if event.widget is self.root:
            self._cleanup()

    def _on_close(self) -> None:
        self._cleanup()
        self.root.destroy()


def launch_gui(initial_pack: Optional[str] = None, initial_mc_dir: Optional[str] = None) -> None:
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MinhMPT.MinecraftModpackInstaller")
        except Exception:
            pass
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    ModpackInstallerApp(root, initial_pack=initial_pack, initial_mc_dir=initial_mc_dir)
    root.mainloop()
