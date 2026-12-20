"""HomePod Cast: stream Windows system audio to 1, 2 or 4 HomePods."""

from concurrent.futures import Future
import ctypes
import hashlib
import json
import math
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.request
import webbrowser
import winreg

import customtkinter as ctk

import engine as eng
import tray
from windows_audio import restore_interrupted

APP_NAME = "HomePod Cast"
VERSION = "1.3.0"
CONFIG_PATH = os.path.join(os.environ.get("APPDATA", "."), "HomePodCast", "config.json")
RELEASES = "https://github.com/GeoAtom/HomePodCast/releases/latest"
DOWNLOADS = "https://github.com/GeoAtom/HomePodCast/releases/download/"
LATEST_API = "https://api.github.com/repos/GeoAtom/HomePodCast/releases/latest"

# Where Windows keeps the programs it starts at sign-in
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "HomePodCast"
# At sign-in the network may not be up yet: scan this often before giving up
AUTOSTART_SCANS = 20
AUTOSTART_RETRY_MS = 5000

# Network buffer choices in ms; None is automatic
BUFFERS = [None, 20, 40, 80, 150, 300]
LANGUAGES = {"zh": "中文", "en": "English"}
FONTS = {"zh": "Microsoft YaHei UI", "en": "Segoe UI"}

# Every widget has a fixed size, so the window is the same in both languages
WIDTH = 340
PAD = 20
LABEL = 56
# The quick settings the tray icon opens, and their gap to the screen's corner
PANEL = 300
MARGIN = 12

# (light, dark)
SURFACE = ("#f5f5f7", "#1c1c1e")
FIELD = ("#e8e8ed", "#2c2c2e")
FIELD_HOVER = ("#dcdce1", "#3a3a3c")
SELECTED = ("#ffffff", "#636366")
TEXT = ("#1d1d1f", "#f5f5f7")
MUTED = ("#6e6e73", "#98989d")
FAINT = ("#c7c7cc", "#48484a")
ACCENT, ACCENT_HOVER, INK = "#ff9f0a", "#f59000", "#1d1d1f"
LINK = ("#b25000", "#ff9f0a")
KNOB = "#ffffff"
AMBER, GREEN, RED = "#ff9f0a", "#34c759", "#ff453a"

STRINGS = {
    "zh": {
        "mode_mono": "单声道",
        "mode_stereo": "立体声",
        "mode_quad": "四声道",
        "role_mono": "扬声器",
        "role_L": "左",
        "role_R": "右",
        "role_FL": "左前",
        "role_FR": "右前",
        "role_RL": "左后",
        "role_RR": "右后",
        "choose": "选择 HomePod",
        "volume": "音量",
        "output": "输出",
        "homepod_only": "仅 HomePod 播放",
        "mute_failed": "无法单独调节应用声音。请关闭“仅 HomePod 播放”或切换输出设备。",
        "muted_source": "此设备无法分离本机声音。请关闭“仅 HomePod 播放”或切换输出设备。",
        "restore_failed": "部分应用的声道音量未能恢复，请重新打开 HomePod Cast。",
        "resume_wait": "未找到上次的音源或音箱，未自动串流。",
        "start": "开始串流",
        "stop": "停止",
        "settings": "设置",
        "source": "音源",
        "source_item": "{name}（{channels} 声道）",
        "buffer": "缓冲",
        "auto": "自动",
        "language": "语言",
        "dropout": "断线",
        "dropout_on": "自动重连掉线的音箱",
        "startup": "自启",
        "startup_on": "登录 Windows 后自动串流",
        "version": "版本",
        "checking": "正在检查…",
        "up_to_date": "已是最新版本",
        "check_failed": "检查失败",
        "downloading": "正在下载 {percent}%",
        "update_hint": "有新版本 {latest}",
        "tray_show": "显示窗口",
        "tray_quit": "退出",
        "tray_hint": "窗口收到了这里，程序还在运行。点图标打开快速设置，右键点图标可以退出。",
        "scanning": "正在扫描局域网…",
        "found": "找到 {count} 台 AirPlay 音箱",
        "none_found": "没有找到 AirPlay 音箱",
        "scan_failed": "扫描失败：{error}",
        "pick_all": "请为每个声道选择一台音箱",
        "no_duplicates": "同一台音箱不能分配给两个声道",
        "connecting": "正在连接…",
        "connect_failed": "连接失败：{error}",
        "stopped": "已停止",
        "interrupted": "已中断：{error}",
        "streaming": "串流中 · 延迟约 {latency} ms · 缓冲 {buffer} ms",
        "streaming_auto": "串流中 · 延迟约 {latency} ms · 自动缓冲 {buffer} ms",
        "testing": "正在 {name} 上播放测试音…",
        "test_failed": "测试音播放失败：{error}",
        "reconnecting": "{names} 断开了连接，正在重连…",
        "waiting": "{names} 正被其他设备使用，空闲后会自动重连。",
        "err_disconnected": "{detail} 断开了连接",
        "err_capture": "音频采集失败：{detail}",
        "err_error": "{detail}",
        "access_hint": "请在“家庭”App → 家庭设置 → 扬声器与电视中允许“同一网络上的任何人”。",
        "firewall_hint": "{names} 连不回本机，不会出声。请在 Windows 防火墙中允许本程序使用专用网络。",
        "quad_hint": "音源只有 {channels} 声道，后置会重复前置。",
    },
    "en": {
        "mode_mono": "Mono",
        "mode_stereo": "Stereo",
        "mode_quad": "Quad",
        "role_mono": "Speaker",
        "role_L": "Left",
        "role_R": "Right",
        "role_FL": "Front L",
        "role_FR": "Front R",
        "role_RL": "Rear L",
        "role_RR": "Rear R",
        "choose": "Choose a HomePod",
        "volume": "Volume",
        "output": "Output",
        "homepod_only": "Play on HomePod only",
        "mute_failed": "Cannot adjust application audio. Turn off HomePod only or change the output.",
        "muted_source": "Cannot isolate this output. Turn off HomePod only or choose another device.",
        "restore_failed": "Some app volume levels could not be restored. Reopen HomePod Cast.",
        "resume_wait": "Saved output or speaker unavailable. Autoplay paused.",
        "start": "Start streaming",
        "stop": "Stop",
        "settings": "Settings",
        "source": "Source",
        "source_item": "{name} ({channels} ch)",
        "buffer": "Buffer",
        "auto": "Auto",
        "language": "Language",
        "dropout": "Dropout",
        "dropout_on": "Reconnect speakers that drop out",
        "startup": "Startup",
        "startup_on": "Stream when I sign in to Windows",
        "version": "Version",
        "checking": "Checking…",
        "up_to_date": "Up to date",
        "check_failed": "Could not check",
        "downloading": "Downloading {percent}%",
        "update_hint": "Version {latest} is out",
        "tray_show": "Show window",
        "tray_quit": "Quit",
        "tray_hint": "The window went here and the app keeps running. Click the icon for "
        "quick settings, right-click it to quit.",
        "scanning": "Scanning the network…",
        "found": "Found {count} AirPlay speaker(s)",
        "none_found": "No AirPlay speakers found",
        "scan_failed": "Scan failed: {error}",
        "pick_all": "Pick a speaker for every channel",
        "no_duplicates": "A speaker cannot serve two channels",
        "connecting": "Connecting…",
        "connect_failed": "Could not connect: {error}",
        "stopped": "Stopped",
        "interrupted": "Interrupted: {error}",
        "streaming": "Streaming · about {latency} ms latency · buffer {buffer} ms",
        "streaming_auto": "Streaming · about {latency} ms latency · auto buffer {buffer} ms",
        "testing": "Playing a test sound on {name}…",
        "test_failed": "Test sound failed: {error}",
        "reconnecting": "{names} disconnected. Reconnecting…",
        "waiting": "{names} is in use by another device. It will reconnect once free.",
        "err_disconnected": "{detail} disconnected",
        "err_capture": "Audio capture failed: {detail}",
        "err_error": "{detail}",
        "access_hint": "In the Home app → Home Settings → Speakers & TV, allow "
        "“Anyone on the Same Network”.",
        "firewall_hint": "{names} cannot reach this PC, so it stays silent. Allow this "
        "app on private networks in Windows Firewall.",
        "quad_hint": "The source has only {channels} channels: rear repeats front.",
    },
}


def system_language() -> str:
    try:
        chinese = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x04
    except (AttributeError, OSError):
        chinese = False
    return "zh" if chinese else "en"


def load_config() -> dict:
    try:
        with open(CONFIG_PATH, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return {}


def save_config(config: dict):
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as file:
            json.dump(config, file, ensure_ascii=False, indent=1)
    except OSError:
        pass


def saved_route(config):
    """Keep the last successful route separate from unconfirmed UI choices."""
    if "last_route" in config:
        return config["last_route"] or {}
    # Older versions stored just the selection. Only exact IDs can resume it.
    return {key: config.get(key) for key in ("mode", "source", "roles")}


def route_matches(route, mode, source_id, chosen):
    if not source_id or route.get("source") != source_id or route.get("mode") != mode:
        return False
    roles = route.get("roles") or {}
    ids = [roles.get(role) for role in eng.MODES[mode]]
    return all(ids) and len(set(ids)) == len(ids) and ids == chosen


def launch_command() -> str:
    """Command line that starts this program streaming, out of the way."""
    if getattr(sys, "frozen", False):
        program = f'"{sys.executable}"'
    else:
        windowed = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        python = windowed if os.path.exists(windowed) else sys.executable
        program = f'"{python}" "{os.path.abspath(__file__)}"'
    return program + " --autostart --minimized"


def startup_command():
    """What Windows runs for us at sign-in, or None."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, RUN_NAME)[0]
    except OSError:
        return None


def set_startup(enabled: bool):
    try:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, launch_command())
            else:
                winreg.DeleteValue(key, RUN_NAME)
    except OSError:
        pass
    return startup_command() is not None


def initialize_startup(first_run: bool):
    """Register once. A missing entry on later launches means the user opted out."""
    current = startup_command()
    if current is None:
        if first_run:
            set_startup(True)
    elif getattr(sys, "frozen", False) and current != launch_command():
        set_startup(True)  # Follow a moved exe only when startup was already on.


def newer_release():
    """The latest release on GitHub if it is newer than this program, or None.

    A dict of its version and of where its exe is, how big, and its SHA-256.
    """

    def numbers(version):
        return tuple(int(part) for part in version.split("."))

    request = urllib.request.Request(
        LATEST_API, headers={"User-Agent": f"HomePodCast/{VERSION}"}
    )
    with urllib.request.urlopen(request, timeout=5) as reply:
        release = json.load(reply)
    latest = release["tag_name"].lstrip("v")
    if numbers(latest) <= numbers(VERSION):
        return None
    exe = next(
        (a for a in release.get("assets", []) if a["name"].lower().endswith(".exe")), {}
    )
    return {
        "version": latest,
        "url": exe.get("browser_download_url", ""),
        "size": exe.get("size"),
        "digest": exe.get("digest"),
    }


def install(release: dict, progress):
    """Put the exe of that release in the place of the one that is running.

    Windows does not let a running exe be overwritten, but it lets it be renamed:
    it stays next to the new one as .old, for the next start to remove. progress is
    told how far the download is, from 0 to 1.
    """
    if not release["url"].startswith(DOWNLOADS):
        raise ValueError("not a release of ours")
    target = sys.executable
    fresh, old = target + ".new", target + ".old"
    request = urllib.request.Request(
        release["url"], headers={"User-Agent": f"HomePodCast/{VERSION}"}
    )
    digest, size = hashlib.sha256(), 0
    with urllib.request.urlopen(request, timeout=30) as reply, open(fresh, "wb") as file:
        while block := reply.read(1 << 16):
            file.write(block)
            digest.update(block)
            size += len(block)
            progress(size / (release["size"] or size))
    if size != release["size"] or release["digest"] not in (
        None, "sha256:" + digest.hexdigest()
    ):
        os.remove(fresh)
        raise ValueError("the download is damaged")
    if os.path.exists(old):
        os.remove(old)
    os.rename(target, old)
    os.rename(fresh, target)


def tidy_up():
    """Remove the exe an update has replaced, once the old program has let go of it."""
    for _ in range(10):
        try:
            os.remove(sys.executable + ".old")
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(1)


def in_background(function) -> Future:
    """Run a blocking function in its own thread."""
    future = Future()

    def work():
        try:
            future.set_result(function())
        except Exception as ex:  # pylint: disable=broad-except
            future.set_exception(ex)

    threading.Thread(target=work, daemon=True).start()
    return future


class VolumeSlider(ctk.CTkSlider):
    """A slider whose wheel, like its mouse, does nothing while it is disabled."""

    def _mouse_scroll_event(self, event):
        if self.cget("state") == "normal":
            super()._mouse_scroll_event(event)


class App:
    def __init__(self):
        self.config = load_config()
        self.lang = self.config.get("language")
        if self.lang not in STRINGS:
            self.lang = system_language()
        self.engine = eng.Engine()
        self.sources = eng.list_sources()
        restore_interrupted(self.sources)
        self.confs = {}  # menu label -> device configuration
        self.pending = []  # (future, callback) resolved on the GUI thread
        self.running = False  # start requested
        self.streaming = False  # start succeeded
        self.testing = 0  # test sounds being played while not streaming
        self.volume_synced = False
        self.show_settings = False
        self.update = None  # a newer release, see newer_release
        self.checking = False  # asking GitHub for one
        self.asked = False  # the question came from a click, so it gets an answer
        self.version_note = None  # what is shown next to the version for a moment
        self.progress = None  # how far the download of the update is, 0 to 1
        self.replaced = False  # the update is in our place and waits to be started
        # --autostart: begin streaming with the saved setup once devices are found.
        # Counts the scans that may still be spent on finding them.
        self.autostart = AUTOSTART_SCANS if "--autostart" in sys.argv else 0
        self.last_route = saved_route(self.config)

        ctk.set_appearance_mode("system")
        self.root = root = ctk.CTk(fg_color=SURFACE)
        root.title(APP_NAME)
        # The built exe carries the icon itself; from source it sits next to us
        icon = (
            sys.executable if getattr(sys, "frozen", False)
            else os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico")
        )
        try:
            root.iconbitmap(icon)
        except tk.TclError:
            pass
        root.resizable(False, False)
        # Closing the window only hides it: the way out is in the tray icon's menu
        root.protocol("WM_DELETE_WINDOW", self.hide)
        self.tray = tray.Tray(APP_NAME, icon, self.stop_now)
        self.hinted = self.config.get("hinted") is True  # told where the window went
        self.panel = None  # the quick settings, made when first opened
        self.panel_closed = 0.0  # when they went away

        initial = self.last_route if self.autostart else self.config
        self.mode = initial.get("mode", "mono")
        if self.mode not in eng.MODES:
            self.mode = "mono"
        self.source_index = next(
            (i for i, s in enumerate(self.sources) if s[0] == initial.get("source")), 0
        )
        saved_buffer = self.config.get("buffer")
        self.buffer = saved_buffer if saved_buffer in BUFFERS else None
        self.reconnect = self.config.get("reconnect") is not False
        self.homepod_only = self.config.get("homepod_only") is not False
        # Share artwork automatically, respecting an earlier explicit opt-out.
        self.covers = self.config.get("covers") is not False
        self.volume = tk.DoubleVar(value=30)
        self.status_text = ("scanning", {}, "")
        self.body = None
        first_run = not self.config
        initialize_startup(first_run)
        self.build()
        self.place()
        if first_run:
            self.remember()
            save_config(self.config)  # there is a first run only once
        if "--minimized" in sys.argv:
            root.withdraw()  # only the tray icon shows
        self.scan()
        if getattr(sys, "frozen", False):
            in_background(tidy_up)
        self.check(asked=False)
        self.tick()

    def place(self):
        """Put the window where it opens: in the middle of the desktop."""
        root = self.root
        root.update_idletasks()
        area = (ctypes.c_long * 4)()  # the desktop without the taskbar
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, area, 0)  # SPI_GETWORKAREA
        left, top, right, bottom = area
        width = root.winfo_reqwidth()
        height = root.winfo_reqheight() + ctypes.windll.user32.GetSystemMetrics(4)  # title
        x = max(left, (left + right - width) // 2)
        y = max(top, (top + bottom - height) // 2)
        tk.Tk.wm_geometry(root, f"+{x}+{y}")  # CTk would scale a position it is given

    def tr(self, key: str, **values) -> str:
        return STRINGS[self.lang][key].format(**values)

    # --- layout -----------------------------------------------------------------

    def build(self):
        """Create all widgets in the current language."""
        if self.body:
            self.body.destroy()
        family = FONTS[self.lang]
        self.font = ctk.CTkFont(family, 13)
        self.small = ctk.CTkFont(family, 12)
        self.bold = ctk.CTkFont(family, 14, "bold")
        self.symbol = ctk.CTkFont("Segoe UI Symbol", 15)

        self.body = body = ctk.CTkFrame(self.root, fg_color="transparent")
        body.pack(padx=PAD, pady=(PAD, 12))

        top = ctk.CTkFrame(body, fg_color="transparent")
        top.pack()
        self.mode_labels = {self.tr(f"mode_{key}"): key for key in eng.MODES}
        self.mode_box = self.segmented(
            top, list(self.mode_labels), self.set_mode, WIDTH - 40, 34, 9
        )
        self.mode_box.set(self.tr(f"mode_{self.mode}"))
        self.mode_box.pack(side="left")
        self.scan_button = self.icon_button(top, "↻", self.scan)
        self.scan_button.pack(side="left", padx=(6, 0))

        self.roles_frame = ctk.CTkFrame(body, fg_color="transparent")
        self.roles_frame.pack(pady=(12, 0))

        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(pady=(8, 0))
        self.label(row, self.tr("volume")).pack(side="left")
        self.volume_scale = VolumeSlider(
            row, from_=0, to=100, variable=self.volume, width=WIDTH - LABEL - 40, height=16,
            fg_color=FIELD, progress_color=MUTED, button_color=TEXT, button_hover_color=TEXT,
            command=lambda _: self.move_volume(), state="disabled",
        )
        self.volume_scale.pack(side="left")
        self.volume_text = ctk.CTkLabel(
            row, width=40, anchor="e", font=self.font, text_color=MUTED
        )
        self.volume_text.pack(side="left")
        self.show_volume()

        self.start_button = ctk.CTkButton(
            body, text=self.tr("start"), command=self.toggle, width=WIDTH, height=44,
            corner_radius=11, font=self.bold, fg_color=ACCENT, hover_color=ACCENT_HOVER,
            text_color=INK, text_color_disabled=MUTED,
        )
        self.start_button.pack(pady=(14, 8))

        self.level = ctk.CTkProgressBar(
            body, width=WIDTH, height=4, fg_color=FIELD, progress_color=FIELD, corner_radius=2
        )
        self.level.pack()
        self.show_level(0.0)

        # Three lines, whatever the text: the window never changes height
        self.status = ctk.CTkLabel(
            body, width=WIDTH, height=56, anchor="nw", justify="left", wraplength=WIDTH,
            font=self.small, text_color=MUTED,
        )
        self.status.pack(pady=(10, 0))

        self.settings_button = ctk.CTkButton(
            body, command=self.toggle_settings, width=WIDTH, height=26, anchor="w",
            font=self.small, fg_color="transparent", hover_color=FIELD, text_color=MUTED,
        )
        self.settings_button.pack()
        self.settings = ctk.CTkFrame(body, fg_color="transparent")

        row = self.setting_row(self.tr("source"))
        self.source_labels = [
            self.tr("source_item", name=name, channels=channels)
            for _, name, channels in self.sources
        ]
        self.source_box = self.menu(row, self.source_labels, self.set_source, WIDTH - LABEL)
        self.source_box.set(self.source_labels[self.source_index])
        self.source_box.pack(side="left")

        row = self.setting_row(self.tr("output"))
        self.homepod_box = self.switch(
            row, self.tr("homepod_only"), self.homepod_only, self.set_homepod_only
        )
        self.homepod_box.pack(side="left")

        row = self.setting_row(self.tr("buffer"))
        self.buffer_labels = [self.tr("auto") if ms is None else f"{ms} ms" for ms in BUFFERS]
        self.buffer_box = self.menu(row, self.buffer_labels, self.set_buffer, WIDTH - LABEL)
        self.buffer_box.set(self.buffer_labels[BUFFERS.index(self.buffer)])
        self.buffer_box.pack(side="left")

        row = self.setting_row(self.tr("language"))
        self.language_box = self.segmented(
            row, list(LANGUAGES.values()), self.set_language, WIDTH - LABEL, 30, 8
        )
        self.language_box.set(LANGUAGES[self.lang])
        self.language_box.pack(side="left")

        row = self.setting_row(self.tr("dropout"))
        self.reconnect_box = self.switch(
            row, self.tr("dropout_on"), self.reconnect, self.set_reconnect
        )
        self.reconnect_box.pack(side="left")

        row = self.setting_row(self.tr("startup"))
        self.startup_box = self.switch(
            row, self.tr("startup_on"), startup_command() is not None, self.set_startup
        )
        self.startup_box.pack(side="left")

        row = self.setting_row(self.tr("version"))
        holder = ctk.CTkFrame(row, width=WIDTH - LABEL, height=26, fg_color="transparent")
        holder.pack_propagate(False)
        holder.pack(side="left")
        # The version asks GitHub for a newer one; the arrow next to it installs that
        self.version_button = ctk.CTkButton(
            holder, command=self.check, width=0, height=26, anchor="w", font=self.font,
            fg_color="transparent", hover_color=FIELD, text_color=MUTED, cursor="hand2",
        )
        self.version_button.pack(side="left")
        self.update_button = ctk.CTkButton(
            holder, command=self.get_update, width=0, height=26, anchor="w",
            font=self.font, fg_color="transparent", hover_color=FIELD, text_color=LINK,
            cursor="hand2",
        )
        self.show_version()

        self.tray.labels = (self.tr("tray_show"), self.tr("tray_quit"))
        self.build_roles()
        self.place_settings()
        self.set_status(*self.status_text)
        self.set_controls(not self.running)
        if self.panel:
            self.panel.destroy()  # made again in the new language when next opened
            self.panel = None

    def label(self, parent, text):
        return ctk.CTkLabel(
            parent, text=text, width=LABEL, anchor="w", font=self.font, text_color=TEXT
        )

    def icon_button(self, parent, glyph, command):
        return ctk.CTkButton(
            parent, text=glyph, command=command, width=34, height=34, corner_radius=9,
            font=self.symbol, fg_color=FIELD, hover_color=FIELD_HOVER, text_color=TEXT,
            text_color_disabled=FAINT,
        )

    def segmented(self, parent, values, command, width, height, radius):
        return ctk.CTkSegmentedButton(
            parent, values=values, command=command, font=self.font, width=width,
            height=height, dynamic_resizing=False, corner_radius=radius, fg_color=FIELD,
            unselected_color=FIELD, unselected_hover_color=FIELD_HOVER,
            selected_color=SELECTED, selected_hover_color=SELECTED, text_color=TEXT,
        )

    def menu(self, parent, values, command, width):
        return ctk.CTkOptionMenu(
            parent, values=values, command=command, width=width, height=34,
            dynamic_resizing=False, corner_radius=9, anchor="w", font=self.font,
            dropdown_font=self.font, fg_color=FIELD, button_color=FIELD,
            button_hover_color=FIELD_HOVER, text_color=TEXT, text_color_disabled=MUTED,
            dropdown_fg_color=SELECTED, dropdown_hover_color=FIELD, dropdown_text_color=TEXT,
        )

    def switch(self, parent, text, value, command):
        """An on/off switch that hands its new state to command."""
        var = tk.BooleanVar(value=value)
        return ctk.CTkSwitch(
            parent, text=text, variable=var, command=lambda: command(var.get()),
            width=WIDTH - LABEL, height=30, font=self.font, text_color=TEXT,
            text_color_disabled=MUTED, fg_color=FAINT, progress_color=GREEN,
            button_color=KNOB, button_hover_color=KNOB,
        )

    def setting_row(self, text):
        row = ctk.CTkFrame(self.settings, fg_color="transparent")
        row.pack(pady=3)
        self.label(row, text).pack(side="left")
        return row

    def build_roles(self):
        """Rebuild the speaker pickers for the selected layout."""
        for child in self.roles_frame.winfo_children():
            child.destroy()
        self.role_vars, self.role_boxes, self.role_dots, self.test_buttons = {}, {}, {}, {}
        for role in eng.MODES[self.mode]:
            row = ctk.CTkFrame(self.roles_frame, fg_color="transparent")
            row.pack(pady=3)
            self.label(row, self.tr(f"role_{role}")).pack(side="left")
            var = tk.StringVar(value=self.tr("choose"))
            box = self.menu(row, [], self.picked_speaker, WIDTH - LABEL - 42 - 18)
            box.configure(variable=var)
            box.pack(side="left")
            test = self.icon_button(row, "♪", lambda role=role: self.test(role))
            test.pack(side="left", padx=(8, 0))
            dot = ctk.CTkLabel(row, text="●", width=18, anchor="e", text_color=FAINT,
                               font=ctk.CTkFont("Segoe UI", 11))
            dot.pack(side="left")
            self.role_vars[role], self.role_boxes[role] = var, box
            self.role_dots[role], self.test_buttons[role] = dot, test
            if self.testing:
                test.configure(state="disabled")
        self.fill_roles()

    def fill_roles(self, previous=None):
        """Offer the scanned devices and restore the saved assignment."""
        labels = list(self.confs)
        saved = (self.last_route if self.autostart else self.config).get("roles") or {}
        for role, box in self.role_boxes.items():
            box.configure(values=labels)
            var = self.role_vars[role]
            wanted = (previous or {}).get(role) or saved.get(role)
            matches = [l for l, c in self.confs.items() if wanted and c.identifier == wanted]
            var.set(matches[0] if len(matches) == 1 else self.tr("choose"))
        if (not self.autostart and len(labels) == 1 and self.mode == "mono"
                and not saved.get("mono") and not previous):
            self.role_vars["mono"].set(labels[0])

    def show_version(self):
        note = "checking" if self.checking and self.asked else self.version_note
        self.version_button.configure(
            text=f"{VERSION}    {self.tr(note)}" if note else VERSION
        )
        if self.progress is not None:
            text = self.tr("downloading", percent=int(self.progress * 100))
        elif self.update:
            text = f"→  {self.update['version']}"
        else:
            self.update_button.pack_forget()
            return
        self.update_button.configure(text=text)
        self.update_button.pack(side="left")

    def place_settings(self):
        arrow = "▴" if self.show_settings else "▾"
        hint = (
            f"    {self.tr('update_hint', latest=self.update['version'])}"
            if self.update else ""
        )
        self.settings_button.configure(text=f"{self.tr('settings')}  {arrow}{hint}")
        if self.show_settings:
            self.settings.pack(pady=(2, 0))
        else:
            self.settings.pack_forget()

    def show_level(self, value: float):
        # An empty bar still draws a sliver, so it takes the track colour at zero
        self.level.configure(progress_color=GREEN if value > 0 else FIELD)
        self.level.set(value)

    def show_volume(self):
        self.volume_text.configure(text=f"{self.volume.get():.0f}")

    def set_status(self, key: str, values: dict = None, extra: str = ""):
        """Show a translatable status; remembered so a language switch can redo it."""
        self.status_text = (key, values or {}, extra)
        text = self.tr(key, **(values or {})) + extra
        channels = self.sources[self.source_index][2]
        if self.mode == "quad" and channels < 4 and not extra:
            text += "\n" + self.tr("quad_hint", channels=channels)
        self.status.configure(text=text)

    def set_controls(self, enabled: bool):
        state = "normal" if enabled else "disabled"
        for widget in [*self.role_boxes.values(), self.source_box, self.buffer_box,
                       self.reconnect_box, self.mode_box, self.language_box,
                       self.scan_button]:
            widget.configure(state=state)
        # A switch keeps its colours when it is locked: grey says it cannot be flipped
        self.reconnect_box.configure(
            progress_color=GREEN if enabled else MUTED,
            button_color=KNOB if enabled else FIELD,
        )
        # The volume belongs to the stream: live while streaming, dimmed otherwise
        self.volume_scale.configure(
            state="disabled" if enabled else "normal",
            button_color=FAINT if enabled else TEXT,
            button_hover_color=FAINT if enabled else TEXT,
            progress_color=FAINT if enabled else MUTED,
        )

    def remember(self):
        """Store the current choices in self.config."""
        roles = dict(self.config.get("roles", {}))
        for role, var in self.role_vars.items():
            if var.get() in self.confs:
                roles[role] = self.confs[var.get()].identifier
        self.config = {
            "language": self.lang,
            "mode": self.mode,
            "source": self.sources[self.source_index][0],
            "buffer": self.buffer,
            "reconnect": self.reconnect,
            "homepod_only": self.homepod_only,
            "covers": self.covers,
            "last_route": self.last_route,
            "roles": roles,
            "hinted": self.hinted,
        }

    # --- choices ----------------------------------------------------------------

    def set_mode(self, label):
        self.autostart = 0
        self.remember()
        self.mode = self.mode_labels[label]
        self.build_roles()
        self.set_status(*self.status_text)

    def set_source(self, label):
        self.autostart = 0
        self.source_index = self.source_labels.index(label)
        self.set_status(*self.status_text)

    def set_buffer(self, label):
        self.buffer = BUFFERS[self.buffer_labels.index(label)]

    def set_reconnect(self, enabled):
        self.reconnect = enabled

    def set_startup(self, enabled):
        # Show the actual registration if Windows refused the change.
        actual = set_startup(enabled)
        if actual != enabled:
            if actual:
                self.startup_box.select()
            else:
                self.startup_box.deselect()

    def picked_speaker(self, _):
        self.autostart = 0

    def set_homepod_only(self, enabled):
        self.homepod_only = enabled
        self.config["homepod_only"] = enabled
        save_config(self.config)
        if self.streaming:
            self.engine.set_homepod_only(enabled)

    def set_language(self, label):
        self.remember()
        self.lang = next(key for key, name in LANGUAGES.items() if name == label)
        self.config["language"] = self.lang
        save_config(self.config)
        self.build()

    def toggle_settings(self):
        self.show_settings = not self.show_settings
        self.place_settings()

    # --- actions ----------------------------------------------------------------

    def scan(self):
        self.scan_button.configure(state="disabled")
        self.set_status("scanning")
        self.pending.append((self.engine.scan(), self.scanned))

    def scanned(self, confs, error):
        if self.running:
            return  # a scan started before the user pressed Start
        self.scan_button.configure(state="normal")
        if error:
            self.set_status("scan_failed", {"error": error})
            if self.autostart and not self.running:
                self.retry_autostart()
            return
        previous = {
            role: self.confs[var.get()].identifier for role, var in self.role_vars.items()
            if var.get() in self.confs
        }
        names = [c.name for c in confs]
        self.confs = {
            # Two speakers may share a name; the address tells them apart
            (c.name if names.count(c.name) == 1 else f"{c.name} ({c.address})"): c
            for c in confs
        }
        self.fill_roles(None if self.autostart else previous)
        if confs:
            self.set_status("found", {"count": len(confs)})
        else:
            self.set_status("none_found")
        if self.autostart and not self.running:
            chosen = [self.role_vars[role].get() for role in eng.MODES[self.mode]]
            ids = [self.confs[label].identifier if label in self.confs else None
                   for label in chosen]
            if route_matches(self.last_route, self.mode, self.sources[self.source_index][0], ids):
                self.toggle()
            else:
                self.set_status("resume_wait")
                self.retry_autostart()

    def retry_autostart(self):
        """Scan again in a while: at sign-in the speakers may not be reachable yet."""
        self.autostart -= 1
        if self.autostart > 0:
            self.root.after(AUTOSTART_RETRY_MS, self.rescan)

    def rescan(self):
        if self.autostart and not self.running and not self.testing:
            self.scan()

    def check(self, asked=True):
        """Ask GitHub for a newer release. A click on the version is told the answer."""
        if self.checking or self.progress is not None:
            return
        self.checking, self.asked, self.version_note = True, asked, None
        self.show_version()
        self.pending.append((in_background(newer_release), self.checked))

    def checked(self, release, error):
        self.checking = False
        if not error:
            self.update = release
        if self.asked and (error or not release):
            self.version_note = note = "check_failed" if error else "up_to_date"
            self.root.after(4000, lambda: self.forget_note(note))
        self.show_version()
        self.place_settings()

    def forget_note(self, note):
        if self.version_note == note:
            self.version_note = None
            self.show_version()

    def get_update(self):
        """Download the newer release, put it in our place and start it."""
        if self.progress is not None:
            return
        if not getattr(sys, "frozen", False) or not self.update["url"]:
            webbrowser.open(RELEASES)  # run from source: there is no exe to replace
            return
        self.progress = 0.0
        self.show_version()
        release = self.update
        self.pending.append(
            (in_background(lambda: install(release, self.downloaded)), self.installed)
        )

    def downloaded(self, part):
        self.progress = part  # shown by tick: this is the download's thread

    def installed(self, _, error):
        self.progress = None
        if error:
            # The folder may not be ours to write to: the browser can still get it
            self.show_version()
            webbrowser.open(RELEASES)
        else:
            self.replaced = True  # tick starts it

    def restart(self):
        """Hand over to the exe that has taken our place."""
        resume = ["--autostart"] if self.running else []
        self.stop_now()
        self.tray.close()  # or the new copy would take us for a running one
        # A PyInstaller exe that starts itself is taken for its own child otherwise
        subprocess.Popen(
            [sys.executable, *resume],
            env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"),
        )
        self.root.destroy()

    def test(self, role):
        self.autostart = 0
        """Play a test sound on the speaker picked for this channel."""
        label = self.role_vars[role].get()
        if label not in self.confs or (self.running and not self.streaming):
            return
        conf = self.confs[label]
        if not self.streaming:
            # A short stream of its own: nothing else can start meanwhile
            self.testing += 1
            self.start_button.configure(state="disabled")
            for button in self.test_buttons.values():
                button.configure(state="disabled")
            self.role_dots[role].configure(text_color=AMBER)
            self.set_status("testing", {"name": conf.name})
        self.pending.append((self.engine.identify(conf), self.tested))

    def tested(self, _, error):
        if self.streaming or not self.testing:
            return
        self.testing -= 1
        self.start_button.configure(state="normal")
        for button in self.test_buttons.values():
            button.configure(state="normal")
        for dot in self.role_dots.values():
            dot.configure(text_color=FAINT)
        if error:
            self.set_status("test_failed", {"error": str(error) or type(error).__name__})
        elif self.confs:
            self.set_status("found", {"count": len(self.confs)})

    def toggle(self):
        self.autostart = 0
        if self.testing or (self.running and not self.streaming):
            return
        if self.running:
            self.start_button.configure(state="disabled")
            self.pending.append((self.engine.stop(), lambda *_: self.stopped("stopped")))
            return

        chosen = [self.role_vars[role].get() for role in eng.MODES[self.mode]]
        if not all(label in self.confs for label in chosen):
            self.set_status("pick_all")
            return
        if len(set(chosen)) != len(chosen):
            self.set_status("no_duplicates")
            return

        self.remember()
        save_config(self.config)
        source_id, _, channels = self.sources[self.source_index]
        confs = [self.confs[label] for label in chosen]

        self.running = True
        self.homepod_box.configure(state="disabled")
        self.volume_synced = False
        self.set_controls(False)
        self.start_button.configure(state="disabled")
        self.set_status("connecting")
        for dot in self.role_dots.values():
            dot.configure(text_color=AMBER)
        future = self.engine.start(
            confs, self.mode, source_id, channels, self.buffer, self.reconnect,
            self.homepod_only, self.covers,
        )
        self.pending.append((future, self.started))

    def started(self, _, error):
        self.homepod_box.configure(state="normal")
        self.start_button.configure(state="normal")
        if error:
            reason = f"{type(error).__name__} {error}".lower()
            hint = "\n" + self.tr("access_hint") if "auth" in reason or "pair" in reason else ""
            self.stopped(
                "connect_failed", {"error": str(error) or type(error).__name__}, hint
            )
            return
        self.streaming = True
        self.last_route = {
            "mode": self.mode,
            "source": self.sources[self.source_index][0],
            "roles": {r: self.confs[v.get()].identifier for r, v in self.role_vars.items()},
        }
        self.config["last_route"] = self.last_route
        save_config(self.config)
        self.start_button.configure(
            text=self.tr("stop"), fg_color=FIELD, hover_color=FIELD_HOVER, text_color=TEXT
        )

    def stopped(self, key: str, values: dict = None, extra: str = ""):
        self.running = self.streaming = False
        if self.engine.status()["mute_warning"] == "restore_failed":
            extra += "\n" + self.tr("restore_failed")
        self.set_controls(True)
        self.start_button.configure(
            state="normal", text=self.tr("start"), fg_color=ACCENT, hover_color=ACCENT_HOVER,
            text_color=INK,
        )
        self.set_status(key, values, extra)
        self.show_level(0.0)
        for dot in self.role_dots.values():
            dot.configure(text_color=FAINT)

    def move_volume(self):
        self.show_volume()
        self.apply_volume()

    def apply_volume(self):
        if self.streaming:
            self.engine.set_volume(self.volume.get())

    def sync_volume(self, outputs):
        """Do not propagate one muted receiver's volume to every other speaker."""
        self.volume_synced = True
        volumes = [o["volume"] for o in outputs if o["volume"] is not None]
        if not volumes:
            return
        audible = [level for level in volumes if level > 0]
        self.volume.set(min(audible, default=0))
        self.show_volume()
        if len(outputs) > 1 and len(audible) == len(outputs):
            self.apply_volume()

    def hide(self):
        """Put the window away; the tray icon brings it back."""
        self.root.withdraw()
        if not self.hinted:
            self.hinted = True
            self.remember()
            save_config(self.config)
            self.tray.notify(APP_NAME, self.tr("tray_hint"))

    def show(self):
        self.hide_panel()
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    # --- quick settings, from the tray icon -----------------------------------------

    def build_panel(self):
        """A small window by the tray with what is changed most: speakers, volume, start.

        Its controls share their variables and actions with the window's, and take
        their look from them, so the two never disagree.
        """
        self.panel = panel = tk.Toplevel(self.root)
        panel.withdraw()
        panel.overrideredirect(True)  # no frame, and no button on the taskbar
        panel.attributes("-topmost", True)
        panel.bind("<Escape>", lambda _: self.hide_panel())
        frame = ctk.CTkFrame(panel, fg_color=SURFACE, corner_radius=0)
        frame.pack()
        body = ctk.CTkFrame(frame, fg_color="transparent")
        body.pack(padx=16, pady=(16, 8))

        self.panel_mode = self.segmented(
            body, list(self.mode_labels), self.pick_mode, PANEL, 30, 8
        )
        self.panel_mode.pack()
        self.panel_roles = ctk.CTkFrame(body, fg_color="transparent")
        self.panel_roles.pack(pady=(8, 0))
        self.panel_layout = None  # what the speaker pickers were made for

        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(pady=(6, 0))
        self.label(row, self.tr("volume")).pack(side="left")
        self.panel_volume = VolumeSlider(
            row, from_=0, to=100, variable=self.volume, width=PANEL - LABEL - 40,
            height=16, fg_color=FIELD, command=lambda _: self.move_volume(),
        )
        self.panel_volume.pack(side="left")
        self.panel_volume_text = ctk.CTkLabel(
            row, width=40, anchor="e", font=self.font, text_color=MUTED
        )
        self.panel_volume_text.pack(side="left")

        self.panel_start = ctk.CTkButton(
            body, command=self.toggle, width=PANEL, height=40, corner_radius=10,
            font=self.bold, text_color_disabled=MUTED,
        )
        self.panel_start.pack(pady=(12, 8))
        self.panel_level = ctk.CTkProgressBar(
            body, width=PANEL, height=4, fg_color=FIELD, corner_radius=2
        )
        self.panel_level.pack()
        self.panel_status = ctk.CTkLabel(
            body, width=PANEL, height=56, anchor="nw", justify="left", wraplength=PANEL,
            font=self.small, text_color=MUTED,
        )
        self.panel_status.pack(pady=(8, 0))
        ctk.CTkButton(
            body, text=f"{self.tr('tray_show')}  ›", command=self.show, width=PANEL,
            height=26, anchor="w", font=self.small, fg_color="transparent",
            hover_color=FIELD, text_color=MUTED,
        ).pack()

    def build_panel_roles(self):
        """The speaker pickers, for the layout and the speakers there are now."""
        for child in self.panel_roles.winfo_children():
            child.destroy()
        self.panel_boxes, self.panel_dots = {}, {}
        for role, var in self.role_vars.items():
            row = ctk.CTkFrame(self.panel_roles, fg_color="transparent")
            row.pack(pady=3)
            self.label(row, self.tr(f"role_{role}")).pack(side="left")
            box = self.menu(row, list(self.confs), self.picked_speaker, PANEL - LABEL - 18)
            box.configure(variable=var)
            box.pack(side="left")
            dot = ctk.CTkLabel(row, text="●", width=18, anchor="e",
                               font=ctk.CTkFont("Segoe UI", 11))
            dot.pack(side="left")
            self.panel_boxes[role], self.panel_dots[role] = box, dot
        self.panel_layout = (self.role_vars, list(self.confs))

    def pick_mode(self, label):
        self.mode_box.set(label)
        self.set_mode(label)

    def panel_open(self) -> bool:
        return bool(self.panel) and self.panel.winfo_viewable()

    def toggle_panel(self):
        if self.panel_open():
            self.hide_panel()
        # A click on the icon takes the focus away first, which has closed them already
        elif time.monotonic() - self.panel_closed > 0.5:
            self.open_panel()

    def open_panel(self):
        if not self.panel:
            self.build_panel()
        self.refresh_panel()
        self.place_panel()
        panel = self.panel
        panel.deiconify()
        panel.lift()
        panel.focus_force()
        panel.update_idletasks()
        self.panel_hwnd = int(panel.wm_frame(), 16)
        tray.round_corners(self.panel_hwnd)
        self.panel_focused = False  # until Windows has put them in front

    def place_panel(self):
        """Size the panel to its content, in the corner of the screen by the tray."""
        panel = self.panel
        panel.update_idletasks()
        (left, top, right, bottom), at_right, at_bottom = tray.corner()
        width, height = panel.winfo_reqwidth(), panel.winfo_reqheight()
        x = right - MARGIN - width if at_right else left + MARGIN
        y = bottom - MARGIN - height if at_bottom else top + MARGIN
        panel.geometry(f"{width}x{height}+{x}+{y}")

    def hide_panel(self):
        if self.panel_open():
            self.panel.withdraw()
            self.panel_closed = time.monotonic()

    def watch_panel(self):
        """Close the panel once the user turns to another window, as a flyout does."""
        front = tray.foreground()
        if front == self.panel_hwnd:
            self.panel_focused = True
        elif self.panel_focused and (
            not tray.ours(front) or front == int(self.root.wm_frame(), 16)
        ):
            self.hide_panel()

    def refresh_panel(self):
        """Give the panel's controls the state and look of the window's."""
        if self.panel_layout != (self.role_vars, list(self.confs)):
            self.build_panel_roles()
            if self.panel_open():
                self.place_panel()  # another layout has another number of speakers
        pairs = [
            (self.mode_box, self.panel_mode, ["state"]),
            (self.volume_scale, self.panel_volume,
             ["state", "button_color", "button_hover_color", "progress_color"]),
            (self.volume_text, self.panel_volume_text, ["text"]),
            (self.start_button, self.panel_start,
             ["text", "state", "fg_color", "hover_color", "text_color"]),
            (self.level, self.panel_level, ["progress_color"]),
            (self.status, self.panel_status, ["text"]),
        ]
        for role, box in self.panel_boxes.items():
            pairs.append((self.role_boxes[role], box, ["state"]))
            pairs.append((self.role_dots[role], self.panel_dots[role], ["text_color"]))
        for source, target, keys in pairs:
            # Only what changed: setting anything redraws the widget
            changes = {k: source.cget(k) for k in keys if source.cget(k) != target.cget(k)}
            if changes:
                target.configure(**changes)
        if self.panel_mode.get() != self.mode_box.get():
            self.panel_mode.set(self.mode_box.get())
        if self.panel_level.get() != self.level.get():
            self.panel_level.set(self.level.get())

    def stop_now(self):
        """End the stream and wait for it, so the speakers are let go."""
        try:
            self.engine.stop().result(3)
        except Exception:  # pylint: disable=broad-except
            pass

    def quit(self):
        self.stop_now()
        self.tray.close()
        self.root.destroy()

    # --- periodic update --------------------------------------------------------

    def tick(self):
        while not self.tray.clicks.empty():
            click = self.tray.clicks.get()
            if click == "quit":
                self.quit()
                return
            if click == "panel":
                self.toggle_panel()
            else:
                self.show()

        for item in [p for p in self.pending if p[0].done()]:
            self.pending.remove(item)
            future, callback = item
            if future.cancelled():
                continue
            error = future.exception()
            callback(None if error else future.result(), error)

        if self.replaced:
            self.restart()
            return
        if self.progress is not None:
            self.show_version()

        st = self.engine.status()
        if self.streaming and st["state"] == "streaming":
            if not self.volume_synced:
                self.sync_volume(st["outputs"])
            decibel = 20 * math.log10(max(st["level"], 1e-6))
            self.show_level(min(max(0.0, 1 + decibel / 60), 1.0))

            silent, lost, busy = [], [], []
            for role, out in zip(eng.MODES[self.mode], st["outputs"]):
                synced = out["online"] and out["timing"] > 0
                late = out["online"] and not synced and out["age"] > 5
                self.role_dots[role].configure(
                    text_color=GREEN if synced else RED if late else AMBER
                )
                if late:
                    silent.append(out["name"])
                elif not out["online"]:
                    (busy if out["busy"] else lost).append(out["name"])
            if lost:
                self.set_status("reconnecting", {"names": ", ".join(lost)})
            elif busy:
                self.set_status("waiting", {"names": ", ".join(busy)})
            elif silent:
                self.set_status("firewall_hint", {"names": ", ".join(silent)})
            elif st["mute_warning"]:
                self.set_status(st["mute_warning"])
            else:
                self.set_status(
                    "streaming_auto" if st["auto"] else "streaming",
                    {"latency": round(st["latency"]), "buffer": round(st["buffer"])},
                )
        elif self.streaming and st["state"] == "idle" and st["error"]:
            code, detail = st["error"]
            self.stopped("interrupted", {"error": self.tr(f"err_{code}", detail=detail)})

        if self.panel_open():
            self.watch_panel()
        if self.panel_open():
            self.refresh_panel()
        self.root.after(100, self.tick)

    def run(self):
        try:
            self.root.mainloop()
        finally:
            if self.engine.state not in ("idle", "stopping"):
                self.stop_now()


if __name__ == "__main__":
    # A second copy would fight the first over the speakers: show that one instead
    if not tray.show_running():
        App().run()
