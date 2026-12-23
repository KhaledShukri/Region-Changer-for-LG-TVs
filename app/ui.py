"""The window. Slow work runs on its own threads; only the main thread touches the window (see pump)."""
import ctypes
import ipaddress
import json
import os
import queue
import re
import shutil
import tempfile
import threading
import time
import tkinter
import traceback
import webbrowser
from ctypes import wintypes
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import ImageTk

from . import GUIDE_URL, VERSION, header_art, regions, sharing, update, vpn
from .texts import NOTICES, problem, rtl, t
from .tv import TV, Backups, Cancelled, TVError, data_folder, find_tvs, resource

NAME = "Region Changer for LG TVs"
WINDOW, CARD, BORDER, INNER, MUTED, TEXT = "#EEF2FB", "#FFFFFF", "#C3CCE8", "#E9EDF9", "#565F82", "#1C2140"
ACCENT, ACCENT_DARK, BUTTON, BUTTON_DARK, DANGER = "#D62D68", "#B5214F", "#4A5BD0", "#3C4BB8", "#C81E46"
COLOURS = {"info": TEXT, "success": "#0E7A4A", "error": "#C01F3C", "warning": "#8A5A00", "hint": "#1F56C4", "section": "#6B3FC4", "fix": "#0B7A70"}
BUSY_BOX, OK_BOX, PROBLEM_BOX, NOTE_BOX = "#DDE6FF", "#D5F2E2", "#FFEDC2", "#E6F0FA"
LINES, DOWNLOADS = 5000, "region-changer-"  # the most lines on the screen; how our folders in Temp begin
STATUS_COLOUR = {regions.TESTED: COLOURS["success"], regions.REPORTED: COLOURS["hint"], regions.LISTED: COLOURS["warning"]}
OUTLINE = {"fg_color": "transparent", "border_width": 1.35, "text_color": TEXT, "hover_color": INNER, "border_color": MUTED}

ctk.set_appearance_mode("light")
theme = ctk.ThemeManager.theme
theme["CTkFont"]["family"] = "Segoe UI"  # the usual font has no Arabic
theme["CTkLabel"]["text_color"] = [TEXT, TEXT]
theme["CTkButton"].update(corner_radius=18, border_width=0, fg_color=[BUTTON] * 2, hover_color=[BUTTON_DARK] * 2, border_color=[BORDER] * 2, text_color=["#FFFFFF"] * 2)
theme["CTkEntry"].update(corner_radius=14, border_width=1.35, fg_color=["#F5F7FD"] * 2, border_color=["#B7C0E2"] * 2, text_color=[TEXT] * 2)
theme["CTkComboBox"].update(corner_radius=14, border_width=1.35, fg_color=["#F5F7FD"] * 2, border_color=["#B7C0E2"] * 2, button_color=["#B7C0E2"] * 2, text_color=[TEXT] * 2)
theme["CTkOptionMenu"].update(corner_radius=14, fg_color=["#F5F7FD"] * 2, text_color=[TEXT] * 2, button_color=[BUTTON] * 2, button_hover_color=[BUTTON_DARK] * 2)


def is_address(text):
    try:
        ipaddress.IPv4Address(text)
        return True
    except ValueError:
        return False


def is_passphrase(text):
    return bool(re.fullmatch(r"[A-Za-z0-9]{6}", text))


def reason(facts):
    """What the line at the bottom says: a key of PROBLEMS, or None when everything is in order.
    facts: last, connected, tv (what the search found), ip, passphrase, vpn (is the VPN step in use) and what is known about it."""
    if facts.get("last"):
        return facts["last"]
    if facts.get("connected"):
        return None
    if facts.get("tv") in ("ready", None) and is_address(facts.get("ip", "")) and (facts.get("tv") or is_passphrase(facts.get("passphrase", ""))):
        return "ready" if is_passphrase(facts.get("passphrase", "")) else "need_pass"
    if facts.get("tv") in ("ready", "choose", "key_off", "dev_off"):
        return "choose" if facts["tv"] == "ready" else facts["tv"]
    if facts.get("vpn"):
        for name, wrong, key in (("installed", False, "vpn_missing"), ("login", False, "vpn_login"), ("vpn_connected", False, "vpn_off"),
                                 ("cable", False, "share_no_cable"), ("sharing", False, "share_off"), ("gives", False, "share_no_address")):
            if facts.get(name) is wrong:
                return key
        return "not_found_cable" if facts.get("searched") else "looking"
    return "not_found" if facts.get("searched") else "looking"


def tidy(folder=None):
    """Removes installers this program downloaded more than a day ago. A folder with anything else in it is left alone."""
    for old in Path(folder or tempfile.gettempdir()).glob(DOWNLOADS + "*"):
        try:
            if old.is_dir() and time.time() - old.stat().st_mtime > 86400 and all(re.fullmatch(r"Region-Changer-for-LG-TVs-Setup\.exe|Windscribe_[\d.]+_amd64\.exe", f.name) for f in old.iterdir()):
                shutil.rmtree(old, ignore_errors=True)
        except OSError:
            pass


class Log:
    """One file a day, kept for 30 days. The passphrase never gets into it."""

    def __init__(self, folder=None):
        self.folder, self.secret, self.lock = folder or data_folder() / "logs", "", threading.Lock()
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            for old in self.folder.glob("????-??-??.log"):
                if time.time() - old.stat().st_mtime > 30 * 86400:
                    old.unlink()
        except OSError:
            pass

    def clean(self, text):
        return re.sub(re.escape(self.secret), "••••••", text, flags=re.IGNORECASE) if is_passphrase(self.secret) else text

    def write(self, line):
        try:
            with self.lock, open(self.folder / time.strftime("%Y-%m-%d.log"), "a", encoding="utf-8") as file:
                file.write(line + "\n")
        except OSError:
            pass


class App(ctk.CTk):
    def __init__(self, backups=None, folder=None, search=True):
        super().__init__(fg_color=WINDOW)
        self.folder = folder or data_folder()
        try:
            self.settings = dict(json.loads((self.folder / "settings.json").read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            self.settings = {}
        self.lang = "ar" if self.settings.get("language") == "ar" else "en"
        self.backups, self.file, self.events, self.lines = backups or Backups(), Log(self.folder / "logs"), queue.Queue(), []
        self.tv = self.current = self.original = self.busy = self.last = self.result = self.result_of = None  # result_of: (TV, its address)
        self.pending = {}  # TV -> code that was written and still needs a look after the restart
        self.failed = self.tried = None  # (address, passphrase) pairs, so nothing is tried again and again by itself
        self.cancelled, self.closing, self.progress = threading.Event(), None, ""
        self.seen, self.addresses, self.filled, self.searched, self.rounds, self.search_after, self.searching = None, [], "", False, 0, 0.0, False
        self.vpn, self.facts, self.facts_at, self.checking, self.tv_exit = vpn.Windscribe(self.log, self.cancelled.is_set), {}, 0.0, False, None
        self.places, self.popups, self.showing, self.words, self.new_version = dict(vpn.START), [], False, [], None
        self.steps, self.hero_key, self.drawn_result = {}, None, None
        threading.excepthook = lambda a: self.log("".join(traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback)), "error")
        self.title(NAME)
        try:
            self.iconbitmap(str(resource("icon.ico")))
        except Exception:  # noqa: BLE001 - only a picture
            pass
        self.geometry("1180x820")
        self.minsize(1040, 720)
        self.build()
        self.set_language(self.lang)
        self.show_vpn()
        self.fit_to_screen()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.log(f"{NAME} {VERSION}. This log is saved in {self.file.folder}")
        self.after(80, self.pump)
        self.after(600, self.watch)
        self.after(250, self.search_soon) if search else None
        threading.Thread(target=self.look_for_update, daemon=True).start()

    def report_callback_exception(self, *error):
        """A windowed program has no console, so an error behind a button would be lost."""
        self.log("".join(traceback.format_exception(*error)), "error")

    # ------------------------------------------------------------ small helpers
    def tr(self, key, **values):
        return t(key, self.lang, **values)

    def word(self, widget, key):
        """Remembers which sentence a widget shows, for the language buttons."""
        self.words.append((widget, key))
        return widget

    def label(self, parent, key="", size=12, colour=MUTED, bold=False, **more):
        widget = ctk.CTkLabel(parent, text="", font=ctk.CTkFont(size=size, weight="bold" if bold else "normal"), text_color=colour, **more)
        return self.word(widget, key) if key else widget

    def button(self, parent, key, command, icon=None, colour="#FFFFFF", **more):
        widget = self.word(ctk.CTkButton(parent, text="", command=command, **more), key)
        picture = header_art.icon(icon, colour) if icon else None
        if picture:
            widget.configure(image=ctk.CTkImage(picture, picture, (16, 16)), compound="right")
        return widget

    @staticmethod
    def card(parent):
        return ctk.CTkFrame(parent, corner_radius=20, fg_color=CARD, border_width=1.35, border_color=BORDER)

    def save_settings(self, **values):
        self.settings.update(values)
        try:
            (self.folder / "settings.json").write_text(json.dumps(self.settings), encoding="utf-8")
        except OSError as exc:
            self.log(f"Settings not saved: {exc}", "warning")

    def fit_to_screen(self):
        """The whole window is visible on any screen size and Windows scaling: smaller widgets first, then as large as the screen."""
        try:
            area = wintypes.RECT()
            ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0)
            scale = self._get_window_scaling()
            usable, width = area.bottom - area.top - int(40 * scale), int((area.right - area.left) / scale)
            ctk.set_widget_scaling(1.0)
            self.update_idletasks()
            needed = self.winfo_reqheight()
            if needed > usable > 0:
                ctk.set_widget_scaling(max(0.6, usable / needed))
            height = int(usable / scale)
            self.minsize(min(1040, width), int(min(needed, usable) / scale))  # nothing is cut off in a smaller window either
            if self.state() != "zoomed":
                self.geometry(f"{min(1180, width)}x{min(820, height)}+0+0")
                self.state("zoomed")
        except Exception as exc:  # noqa: BLE001 - only looks
            self.log(f"Could not fit the window to the screen: {exc}", "warning")

    # ------------------------------------------------------------ the parts of the window
    def build(self):
        small = self.winfo_screenheight() / self._get_window_scaling() < 820
        head = ctk.CTkFrame(self, fg_color="transparent", height=123 if small else 164)
        head.pack(fill="x")
        head.pack_propagate(False)
        self.hero = tkinter.Canvas(head, highlightthickness=0, borderwidth=0, bg=WINDOW)
        self.hero.place(x=0, y=0, relwidth=1, relheight=1)
        self.hero.bind("<Configure>", lambda _e: self.draw_header())
        self.update_button = ctk.CTkButton(head, text="", width=120, height=26, corner_radius=8, font=ctk.CTkFont(size=12, weight="bold"), fg_color="#FFC428",
                                           hover_color="#FFD766", text_color="#1A1300", command=self.on_update)
        self.language_buttons = {}
        for code, x in (("en", -70), ("ar", -20)):
            self.language_buttons[code] = ctk.CTkButton(head, text=code.upper(), width=44, height=28, corner_radius=14, border_color=BORDER, command=lambda c=code: self.set_language(c))
            self.language_buttons[code].place(relx=1.0, x=x, y=14, anchor="ne")
        self.guide_button = self.button(head, "guide", self.on_guide, width=94, height=28, corner_radius=14)
        self.guide_button.place(relx=1.0, x=-20, y=50, anchor="ne")

        self.build_footer()  # first, so it is never the part that gets cut off
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=20, pady=(0, 6))
        body.grid_columnconfigure((0, 1), weight=1, uniform="half")
        body.grid_rowconfigure(1, weight=1)
        self.build_vpn(body).grid(row=0, column=0, columnspan=2, sticky="nsew", pady=(0, 10))
        self.build_connection(body).grid(row=1, column=0, sticky="nsew", padx=(0, 10))
        right = ctk.CTkFrame(body, fg_color="transparent")
        right.grid(row=1, column=1, sticky="nsew", padx=(10, 0))
        self.build_region(right).pack(fill="x")
        self.build_console(right).pack(fill="both", expand=True, pady=(10, 0))

    def build_footer(self):
        foot = ctk.CTkFrame(self, fg_color="transparent")
        foot.pack(fill="x", side="bottom", padx=24, pady=(4, 10))
        self.line = ctk.CTkLabel(self, text="", font=ctk.CTkFont(size=13, weight="bold"), corner_radius=10, height=50)
        self.line.pack(fill="x", side="bottom", padx=24, pady=(4, 0))
        self.line.bind("<Configure>", lambda _e: self.line._label.configure(wraplength=max(200, self.line.winfo_width() - 40)))
        self.cancel_button = self.button(self.line, "cancel", self.on_cancel, width=90, height=28, fg_color=DANGER, hover_color="#A5163A")
        self.designed = self.label(foot, "designed", 11)
        self.designer = self.label(foot, size=11, colour=ACCENT, bold=True)
        self.designer.configure(text="Khaled Shukri")
        self.designed.pack(side="left")
        self.designer.pack(side="left")
        self.label(foot, "credit", 10).pack(side="left", padx=18)
        self.status = self.label(foot, size=11)
        self.status.pack(side="right")
        self.dot = self.label(foot, size=12)
        self.dot.configure(text="●")
        self.dot.pack(side="right", padx=(0, 6))

    def build_vpn(self, parent):
        card = self.card(parent)
        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=18, pady=(12, 0))
        self.label(top, "vpn", 17, TEXT, True).pack(side="left")
        self.vpn_switch = self.word(ctk.CTkSwitch(top, text="", font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT, progress_color=ACCENT, command=self.on_vpn_switch), "vpn_use")
        self.vpn_switch.pack(side="right")
        if self.settings.get("vpn") is True or sharing.shared():
            self.vpn_switch.select()
        self.vpn_text = self.label(card)
        self.vpn_text.pack(anchor="w", padx=18, pady=(0, 10))
        self.vpn_body = ctk.CTkFrame(card, fg_color="transparent")
        row = ctk.CTkFrame(self.vpn_body, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(0, 8))
        self.get_button = self.button(row, "vpn_get", self.on_vpn_get, 0xE896)
        self.sign_button = self.button(row, "vpn_sign", self.on_vpn_sign, 0xE8D7)
        self.share_button = self.button(row, "vpn_share", self.on_vpn_share, 0xE774, fg_color=ACCENT, hover_color=ACCENT_DARK)
        for widget, pad in ((self.get_button, (0, 6)), (self.sign_button, 6), (self.share_button, (6, 0))):
            widget.pack(side="left", expand=True, fill="x", padx=pad)
        strip = ctk.CTkFrame(self.vpn_body, corner_radius=14, fg_color=INNER)
        strip.pack(fill="x", padx=14, pady=(0, 8))
        self.lights = {}
        for name in ("install", "login", "connect", "share"):
            self.lights[name] = self.label(strip, bold=True)
            self.lights[name].pack(side="left", expand=True, padx=10, pady=6)
        row = ctk.CTkFrame(self.vpn_body, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(0, 8))
        self.label(row, "vpn_place").pack(side="left", padx=(0, 6))
        self.place = ctk.CTkComboBox(row, values=list(self.places), width=210)
        self.place.set(self.settings.get("place") or next(iter(vpn.START)))
        self.place.pack(side="left", padx=(0, 10))
        self.look_button = self.button(row, "vpn_look", self.on_vpn_look, **OUTLINE)
        self.look_button.pack(side="left", fill="x", expand=True)
        self.lan_button = self.button(row, "lan", self.on_lan, width=150, **OUTLINE)
        self.lan_button.pack(side="left", padx=(10, 0))
        self.stop_button = self.button(row, "vpn_stop", self.on_vpn_stop, width=170, **{**OUTLINE, "text_color": DANGER, "border_color": DANGER, "hover_color": "#FCE4EA"})
        self.stop_button.pack(side="left", padx=(10, 0))
        self.lights["tv"] = self.label(row, bold=True)
        self.lights["tv"].pack(side="right", padx=(10, 0))
        return card

    def build_connection(self, parent):
        card = self.card(parent)
        self.label(card, "connection", 17, TEXT, True).pack(anchor="w", padx=18, pady=(14, 6))
        self.label(card, "ip").pack(anchor="w", padx=18, pady=(4, 0))
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(2, 8))
        self.ip = ctk.CTkEntry(row, placeholder_text="192.168.1.50")
        self.ip.pack(side="left", fill="x", expand=True)
        self.scan_button = self.button(row, "scan", self.on_scan, 0xE721, width=118)
        self.scan_button.pack(side="left", padx=(8, 0))
        self.menu = ctk.CTkOptionMenu(card, values=[""], command=self.on_pick)
        self.menu.pack(fill="x", padx=18, pady=(0, 4))
        self.label(card, "wiring", 11, wraplength=480, justify="left").pack(anchor="w", padx=18, pady=(0, 4))
        self.label(card, "passphrase").pack(anchor="w", padx=18, pady=(4, 0))
        self.passphrase = ctk.CTkEntry(card, placeholder_text="ABCDEF")
        self.passphrase.pack(fill="x", padx=18, pady=(2, 12))
        for entry in (self.ip, self.passphrase):
            entry.bind("<KeyRelease>", self.on_typed)
            entry.bind("<Return>", lambda _e: self.on_connect())
            entry.bind("<KP_Enter>", lambda _e: self.on_connect())
        self.connect_button = self.button(card, "connect", self.on_connect, 0xE768)
        self.connect_button.pack(fill="x", padx=18, pady=(0, 12))
        panel = ctk.CTkFrame(card, corner_radius=14, fg_color=INNER)
        panel.pack(fill="x", padx=18, pady=(0, 12))
        self.area = self.label(panel, size=18, colour=TEXT, bold=True)
        self.area.pack(anchor="w", padx=14, pady=(6, 0))
        self.area_name = self.label(panel, size=13, colour=TEXT, height=20)
        self.kept = self.label(panel, size=12, colour=COLOURS["hint"], bold=True, height=20)
        self.details = [self.label(panel, height=20) for _line in range(3)]
        for widget in (self.area_name, *self.details, self.kept):
            widget.pack(anchor="w", padx=14, pady=(0, 6) if widget is self.kept else 0)
        return card

    def build_region(self, parent):
        card = self.card(parent)
        self.label(card, "region", 17, TEXT, True).pack(anchor="w", padx=18, pady=(12, 6))
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=18)
        self.region = ctk.CTkOptionMenu(row, values=[""], command=self.on_choose, dynamic_resizing=False)
        self.region.pack(side="left", fill="x", expand=True)
        self.label(row, "code").pack(side="left", padx=8)
        self.code = ctk.CTkEntry(row, width=90, justify="center", placeholder_text="—")
        self.code.pack(side="left")
        self.code.bind("<KeyRelease>", lambda _e: self.show_choice())
        self.code.bind("<Return>", lambda _e: self.on_apply())
        self.number = self.label(card, size=52, colour=TEXT, bold=True, height=58)
        self.number.pack()
        self.about = self.label(card, height=36)
        self.about.pack(pady=(0, 6))
        self.apply_button = self.button(card, "apply", self.on_apply, 0xE73E, fg_color=ACCENT, hover_color=ACCENT_DARK)
        self.apply_button.pack(fill="x", padx=18, pady=(0, 6))
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(0, 4))
        self.restore_button = self.button(row, "restore", self.on_restore, 0xE7A7, TEXT, **OUTLINE)
        self.reboot_button = self.button(row, "reboot", self.on_reboot, 0xE7E8, DANGER, **{**OUTLINE, "text_color": DANGER, "border_color": DANGER, "hover_color": "#FCE4EA"})
        self.restore_button.pack(side="left", expand=True, fill="x", padx=(0, 4))
        self.reboot_button.pack(side="left", expand=True, fill="x", padx=(4, 0))
        self.outcome = self.label(card, bold=True, wraplength=480)
        self.outcome.pack(anchor="w", padx=18, pady=(0, 8))
        return card

    def build_console(self, parent):
        card = self.card(parent)
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(8, 6))
        self.label(row, "console", 15, TEXT, True).pack(side="left")
        self.button(row, "save", self.on_save, width=100).pack(side="right")
        ctk.CTkButton(row, text="📂", width=36, command=lambda: os.startfile(self.folder), **OUTLINE).pack(side="right", padx=(0, 5))
        self.button(row, "clear", self.on_clear, width=66, **OUTLINE).pack(side="right", padx=(0, 5))
        self.button(row, "copy", self.on_copy, width=66, **OUTLINE).pack(side="right", padx=(0, 5))
        self.console = ctk.CTkTextbox(card, wrap="word", font=ctk.CTkFont("Consolas", 12), fg_color="#F6F8FE", text_color=TEXT, height=70, state="disabled")
        self.console.pack(fill="both", expand=True, padx=18, pady=(0, 10))
        for tag, colour in {**COLOURS, "time": "#6B7280"}.items():
            self.console.tag_config(tag, foreground=colour)
        return card

    # ------------------------------------------------------------ what is shown
    def set_language(self, lang):
        self.lang = lang
        for code, button in self.language_buttons.items():
            on = code == lang
            button.configure(fg_color=ACCENT if on else "#FFFFFF", hover_color=ACCENT_DARK if on else INNER, text_color="#FFFFFF" if on else TEXT, border_width=0 if on else 1.35)
        for widget, key in self.words:
            widget.configure(text=self.tr(key))
        self.designed.pack_forget()
        self.designed.pack(side="left", **({"after": self.designer} if lang == "ar" else {"before": self.designer}))
        side = {"justify": "right" if lang == "ar" else "left"}
        self.outcome.configure(**side)
        self.outcome.pack_configure(anchor="e" if lang == "ar" else "w")
        self.vpn_text.configure(**side)
        self.choices = {self.pair(r.code): r.code for r in regions.REGIONS}
        self.region.configure(values=list(self.choices))
        self.show_menu()
        self.show_vpn()
        self.show_choice()
        self.show_update()
        self.refresh()
        if self.settings.get("language", "en") != lang:
            self.save_settings(language=lang)

    def pair(self, code):
        text = f"{code} · {regions.name(code, self.lang)}"
        return rtl(text) if self.lang == "ar" else text

    def chosen(self):
        text = self.code.get().strip()
        return int(text) if re.fullmatch(r"\d{1,5}", text, re.ASCII) and regions.valid(int(text)) else None

    def show_choice(self):
        code, typed = self.chosen(), self.code.get().strip()
        region = regions.BY_CODE.get(code)
        self.region.set(self.pair(code) if region else self.tr("choose"))
        self.number.configure(text=str(code) if code else "—")
        if code is None:
            return self.about.configure(text=self.tr("bad_code") if typed else "", text_color=COLOURS["error"])
        lines = [regions.name(code, self.lang), self.tr(region.status if region else "unknown_code")]
        if self.original:  # the TV's own code tells which board is really inside
            lines[1] += "  •  " + self.tr("same_hw" if code >> 12 == self.original["code"] >> 12 else "other_hw")
        self.about.configure(text="\n".join(rtl(x) if self.lang == "ar" else x for x in lines), text_color=STATUS_COLOUR[region.status] if region else COLOURS["warning"])

    def show_menu(self, key=None):
        self.menu_key = key or getattr(self, "menu_key", "menu_idle")
        if self.addresses:
            self.menu.configure(values=self.addresses)
            self.menu.set(self.ip.get().strip() if self.ip.get().strip() in self.addresses else self.tr("menu_choose"))
        else:
            self.menu.configure(values=[self.tr(self.menu_key)])
            self.menu.set(self.tr(self.menu_key))

    @property
    def vpn_on(self):
        return bool(self.vpn_switch.get())

    def show_vpn(self):
        self.vpn_text.configure(text=self.tr("vpn_help" if self.vpn_on else "vpn_why"))
        self.vpn_body.pack(fill="x", padx=4, pady=(0, 6)) if self.vpn_on else self.vpn_body.pack_forget()
        self.hero_key = None
        self.refresh()

    def light(self, name, good, place=""):
        end = "" if good is None else "_yes" if good else "_no"
        mark = "" if good is None and not place else "➖ " if good is None else "✅ " if good else "❌ "
        self.lights[name].configure(text=mark + self.tr(f"s_{name}{end}", **({"place": place} if end else {})), text_color=MUTED if good is None else COLOURS["success" if good else "error"])

    def refresh(self):
        """Draws the whole state again. Everything it needs is in the fields of this object."""
        connected, free, f = bool(self.tv and self.current is not None), not self.busy and not self.closing, self.facts
        for widget, ready in ((self.scan_button, True), (self.connect_button, True), (self.menu, bool(self.addresses)), (self.ip, True), (self.passphrase, True), (self.vpn_switch, True),
                              (self.region, True), (self.code, True), (self.apply_button, connected), (self.reboot_button, connected),
                              (self.restore_button, connected and self.original and (self.original["code"] != self.current or self.tv.id in self.pending)),
                              (self.get_button, not f.get("installed")), (self.sign_button, f.get("installed")), (self.share_button, f.get("installed") and f.get("login") is not False),
                              (self.look_button, True), (self.lan_button, True), (self.stop_button, sharing.shared() or f.get("connected"))):
            state = "normal" if free and ready else "disabled"
            if widget.cget("state") != state:
                widget.configure(state=state)
        # the connection card
        self.area.configure(text=self.tr("area", code="—" if self.current is None else self.current))
        name = "" if self.current is None else regions.name(self.current, self.lang)
        self.area_name.configure(text=rtl(name) if self.lang == "ar" else name)
        values = regions.decode(self.current) if self.current is not None else ("—",) * 3
        for widget, field, value in zip(self.details, ("continentIdx", "languageCountry", "hwSettingGroup"), values):
            widget.configure(text=f"{field}: {value if value is not None else '?'}")
        self.kept.configure(text=self.tr("original", when=self.original["saved"][:10], code=self.original["code"]) if self.original else self.tr("original_none"))
        # the result of the last change
        key, code = self.result or ("none", 0)
        colour = {"none": MUTED, "done": COLOURS["success"], "checked": COLOURS["success"], "restart": COLOURS["success"], "refused": COLOURS["error"], "same": COLOURS["error"]}.get(key, COLOURS["warning"])
        self.outcome.configure(text=self.tr("r_" + key, code=code), text_color=colour)
        # the VPN card
        self.light("install", f.get("installed"))
        self.light("login", f.get("login"))
        place = f"{f['place']} · {f['country']}" if f.get("place") and f.get("country") else f.get("place") or f.get("country") or "?"
        self.light("connect", f.get("connected"), place if f.get("connected") else "")
        self.light("share", f.get("gives", None) if f.get("sharing") and f.get("gives") is False else f.get("sharing"))
        self.light("tv", None if not self.tv_exit else self.tv_exit in f.get("countries", []), self.tv_exit or "")
        # header, status and the line at the bottom
        cable = f.get("cable") if self.vpn_on else None
        self.steps = {"cable": cable, "vpn": f.get("connected") if self.vpn_on else None, "sharing": f.get("gives") if f.get("sharing") else f.get("sharing"),
                      "tv": True if connected else None, "apply": True if self.result and self.result[0] in ("done", "checked", "restart") else None}
        self.draw_header()
        self.dot.configure(text_color=COLOURS["success"] if connected else MUTED)
        self.status.configure(text=self.tr("online", ip=self.tv.ip) if connected else self.tr("offline"), text_color=COLOURS["success"] if connected else MUTED)
        self.show_line(connected)

    def show_line(self, connected):
        colour, box = COLOURS["hint"], BUSY_BOX
        if self.closing:
            text = self.tr("closing_long" if time.monotonic() - self.closing > 60 else "closing")
        elif self.busy:
            text = self.tr("busy") + (f"  {self.progress}" if self.progress else "")
        else:
            key = reason({**self.facts, "last": self.last, "connected": connected, "vpn_connected": self.facts.get("connected"), "vpn": self.vpn_on, "tv": self.seen, "searched": self.searched,
                          "ip": self.ip.get().strip(), "passphrase": self.passphrase.get().strip()})
            text, box = (problem(key, self.lang), NOTE_BOX if key in NOTICES else PROBLEM_BOX) if key else (self.tr("connected"), OK_BOX)
            if not key or key in ("done", "restart", "rebooted", "shared"):
                colour, box = COLOURS["success"], OK_BOX
        self.line.configure(text=text, text_color=colour, fg_color=box)
        self.cancel_button.configure(bg_color=box)
        if self.busy and not self.closing and not self.cancelled.is_set():
            self.cancel_button.place(relx=1.0, x=-14, rely=0.5, anchor="e")
        else:
            self.cancel_button.place_forget()

    def draw_header(self):
        width, height, arabic = self.hero.winfo_width(), self.hero.winfo_height(), self.lang == "ar"
        shown = header_art.steps(self.vpn_on)
        key = (width, height, self.lang, self.vpn_on, tuple(self.steps.get(name) for name in shown))
        if width < 200 or height < 40 or key == self.hero_key:
            return
        self.hero_key, k = key, height / header_art.DESIGN_HEIGHT
        picture = header_art.hero(width, height, WINDOW, self.steps, arabic, self.vpn_on)
        self.hero_picture = ImageTk.PhotoImage(picture)
        self.hero.delete("all")
        self.hero.create_image(0, 0, image=self.hero_picture, anchor="nw")

        def put(x, y, text, size, colour=TEXT, bold=False, anchor="center"):
            self.hero.create_text(x, y, text=text, fill=colour, anchor=anchor, font=("Segoe UI", -max(9, int(size * k)), "bold" if bold else "normal"))
        put(26 * k, 34 * k, NAME, 28, bold=True, anchor="w")
        put(28 * k, 64 * k, f"v{VERSION}  ·  Unofficial", 13, MUTED, anchor="w")
        for name, (_icon, _colour, offset) in shown.items():
            put(header_art.step_x(width, k, offset, arabic), 150 * k, self.tr("step_" + name), 16, bold=True)
        for button in (*self.language_buttons.values(), self.guide_button, self.update_button):  # the corners take the colour behind them
            if button.winfo_ismapped():
                x, y = min(width - 1, button.winfo_x() + 2), min(height - 1, button.winfo_y() + 2)
                button.configure(bg_color="#%02x%02x%02x" % picture.getpixel((max(0, x), max(0, y))))

    # ------------------------------------------------------------ console
    def log(self, text, kind="info"):
        """May be called from any thread."""
        clean, now = self.file.clean(str(text)), time.strftime("%H:%M:%S")
        if kind == "info":
            kind = "success" if clean.strip().startswith("[+]") else "error" if clean.strip().startswith("[-]") else kind
        self.file.write(f"{now}  [{kind}] {clean}")
        self.events.put(lambda: self.show_log(now, clean, kind))

    def show_log(self, now, text, kind):
        self.lines.append(f"{now}  {text}")
        self.console.configure(state="normal")
        self.console.insert("end", now + "  ", "time")
        self.console.insert("end", text + "\n", kind)
        if len(self.lines) > LINES:
            extra = self.lines[:-LINES]
            del self.lines[:-LINES]
            self.console.delete("1.0", f"{1 + sum(line.count(chr(10)) + 1 for line in extra)}.0")
        self.console.configure(state="disabled")
        self.console.see("end")

    def on_copy(self):
        self.clipboard_clear()
        self.clipboard_append("\n".join(self.lines))

    def on_clear(self):
        self.lines.clear()
        self.console.configure(state="normal")
        self.console.delete("1.0", "end")
        self.console.configure(state="disabled")

    def on_save(self):
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".txt", initialfile=time.strftime("region-changer-log-%Y-%m-%d.txt"), filetypes=[("Text", "*.txt")])
        if path:
            try:
                with open(path, "w", encoding="utf-8") as file:
                    file.write("\n".join(self.lines))
                self.log(f"Log saved to {path}", "success")
            except OSError as exc:
                self.log(f"The log was not saved: {exc}", "error")

    def on_guide(self):
        webbrowser.open(GUIDE_URL.format(lang=".ar" if self.lang == "ar" else ""))

    # ------------------------------------------------------------ work beside the window
    def pump(self):
        try:
            for _event in range(200):
                self.events.get_nowait()()
        except queue.Empty:
            pass
        except Exception:  # noqa: BLE001 - one bad event must not stop the window
            self.log(traceback.format_exc(), "error")
        self.after(80, self.pump)

    def ask(self, question):
        """From a worker: shows a question in the window and waits for its answer."""
        answered, box = threading.Event(), []

        def show():
            try:
                box.append(None if self.closing else question())
            finally:
                answered.set()
        self.events.put(show)
        while not answered.wait(0.5):
            if self.closing and not self.showing:
                raise Cancelled()
        if self.cancelled.is_set() or not box:
            raise Cancelled()
        return box[0]

    def confirm(self, title, text, **options):
        return messagebox.askyesno(title, text, parent=self, **options)

    def pick(self, key, names):
        """A small window with one button for each name. None when it is closed."""
        window, answer = ctk.CTkToplevel(self, fg_color=WINDOW), []
        window.title(NAME)
        window.resizable(False, False)
        window.transient(self)
        self.showing = True
        ctk.CTkLabel(window, text=self.tr(key), font=ctk.CTkFont(size=15, weight="bold")).pack(padx=30, pady=(20, 10))
        for name in names:
            ctk.CTkButton(window, text=name, width=320, command=lambda n=name: (answer.append(n), window.destroy())).pack(padx=30, pady=4)
        ctk.CTkButton(window, text=self.tr("cancel"), width=320, command=window.destroy, **OUTLINE).pack(padx=30, pady=(4, 20))
        window.geometry(f"+{self.winfo_rootx() + self.winfo_width() // 2 - 190}+{self.winfo_rooty() + 200}")
        window.after(100, window.grab_set)
        self.wait_window(window)
        self.showing = False
        return answer[0] if answer else None

    def note(self, key, **values):
        """The green tick window after a successful change. Windows wait for each other, and closing one always lets the next one in."""
        self.popups.append((key, values))
        self.next_note()

    def next_note(self):
        if self.showing or not self.popups or self.closing:
            return
        self.showing, (key, values) = True, self.popups.pop(0)
        window = ctk.CTkToplevel(self, fg_color=CARD)
        window.title(NAME)
        window.resizable(False, False)
        window.transient(self)
        ctk.CTkLabel(window, text="✔", font=ctk.CTkFont(size=54, weight="bold"), text_color=COLOURS["success"]).pack(pady=(18, 0))
        ctk.CTkLabel(window, text=self.tr(key, **values), font=ctk.CTkFont(size=15), wraplength=420).pack(padx=34, pady=(4, 14))
        ctk.CTkButton(window, text=self.tr("ok"), width=140, command=window.destroy).pack(pady=(0, 20))
        window.geometry(f"+{self.winfo_rootx() + self.winfo_width() // 2 - 240}+{self.winfo_rooty() + 180}")

        def closed(event):
            if event.widget is window:
                self.showing = False
                self.after(50, self.next_note)
        window.bind("<Destroy>", closed)
        window.after(150, window.lift)

    def work(self, title, job, done, failed=None):
        """job runs on its own thread; done(result) or failed(key) runs back in the window."""
        if self.busy or self.closing:
            return False
        self.cancelled.clear()
        self.busy, self.last, self.progress = title, None, ""
        self.file.secret = self.passphrase.get().strip()
        self.log(f"── {title} ──", "section")
        self.refresh()

        def finish(call):
            self.busy, self.progress = None, ""
            try:
                call()
            except Exception:  # noqa: BLE001
                self.log(traceback.format_exc(), "error")
                self.last = "unexpected"
            self.refresh()

        def problem_found(key):
            if self.tv and not self.tv.alive():
                self.disconnect()
            self.last = key
            if failed:
                failed(key)

        def run():
            try:
                result = job()
                call = lambda: done(result)
            except Cancelled:
                self.log("Cancelled", "warning")
                call = lambda: problem_found("cancelled")
            except TVError as exc:
                self.log(str(exc), "error")
                call = lambda key=exc.key: problem_found(key)
            except Exception:  # noqa: BLE001
                self.log(traceback.format_exc(), "error")
                call = lambda: problem_found("unexpected")
            self.events.put(lambda: finish(call))
        threading.Thread(target=run, daemon=True).start()
        return True

    def show_progress(self, text):
        self.events.put(lambda: (setattr(self, "progress", text), self.busy and self.show_line(False)))

    def on_cancel(self):
        self.cancelled.set()
        self.refresh()

    def on_close(self):
        """A write that was sent is allowed to finish and be checked; nothing new starts."""
        if self.closing is None:
            self.closing = time.monotonic()
            self.cancelled.set()
            self.save_settings(place=self.place.get())
        if self.busy:
            self.refresh()
            return self.after(500, self.on_close)
        if self.tv:
            self.tv.close()
        self.destroy()

    # ------------------------------------------------------------ looking around by itself
    def watch(self):
        """Every five seconds: is the TV still there? About every twenty, and only when the VPN step is in use: how far is it?"""
        if self.closing:
            return
        if not self.busy and not self.checking:
            tv, vpn_due = self.tv, self.vpn_on and time.monotonic() - self.facts_at > 20
            if tv or vpn_due:
                self.checking = True

                def look():
                    lost, facts = False, None
                    try:
                        lost = bool(tv and not tv.answers())
                        facts = self.read_facts() if vpn_due else None
                    except Exception:  # noqa: BLE001 - only a look
                        self.log(traceback.format_exc(), "warning")
                    self.events.put(lambda: done(lost, facts))

                def done(lost, facts):
                    self.checking = False
                    if facts is not None:
                        self.show_facts(facts)
                    if lost and tv is self.tv and not self.busy:
                        self.log(f"The connection to the TV at {tv.ip} was lost", "error")
                        self.disconnect()
                        self.last = "ssh_closed"
                        self.search_soon()
                    if not self.busy:
                        self.refresh()
                threading.Thread(target=look, daemon=True).start()
        self.after(5000, self.watch)

    def read_facts(self, places=False, country=False):
        """Runs beside the window. A question without an answer stays None, it is never shown as a No."""
        try:
            facts = self.vpn.state()
        except TVError as exc:
            self.log(str(exc), "warning")
            facts = {"installed": True, "login": None, "connected": None, "place": None}
        facts.update(sharing.look())
        old, same = self.facts, ("place", "connected", "route")
        if facts["connected"]:  # the country is asked again only when the connections changed
            known = old.get("countries") if all(old.get(k) == facts.get(k) for k in same) and not country else []
            facts["countries"] = known or vpn.countries(self.log)
            facts["country"] = next(iter(facts["countries"]), "")
        if facts["login"] and (places or len(self.places) == len(vpn.START)):
            facts["places"] = self.vpn.places()
        return facts

    def show_facts(self, facts):
        listed = facts.pop("places", None)
        if listed:
            self.places = {"Best location": "best", **dict(listed)}
            self.place.configure(values=list(self.places))
        if any(self.facts.get(k) != facts.get(k) for k in ("place", "country", "route", "sharing")):
            self.tv_exit = None  # what the TV saw belongs to the old connection
        reached = {"vpn_downloaded": "installed", "vpn_signing": "login", "vpn_missing": "installed", "vpn_login": "login", "vpn_unverified": "login"}.get(self.last)
        if reached and facts.get(reached):
            self.last = None
        self.facts, self.facts_at = facts, time.monotonic()

    def search_soon(self, delay=100):
        self.rounds, self.search_after = 0, time.monotonic() + delay / 1000
        if not getattr(self, "search_timer", None):
            self.search_timer = self.after(delay, self.search)

    def search(self):
        """Looks for the TV without being asked, until it is connected: every 8 seconds, later every 30."""
        self.search_timer = None
        if self.closing:
            return
        self.search_timer = self.after(8000 if self.rounds < 12 else 30000, self.search)
        if self.tv or self.busy or self.searching or time.monotonic() < self.search_after:
            return
        self.searching, self.rounds, shared = True, self.rounds + 1, self.facts.get("address") or ""

        def look():
            found = None
            try:
                found = find_tvs(stopped=lambda: bool(self.busy or self.closing or self.tv), shared=shared)
            except Cancelled:
                pass
            except Exception:  # noqa: BLE001
                self.log(traceback.format_exc(), "warning")
            self.events.put(lambda: done(found))

        def done(found):
            self.searching = False
            if found and not self.tv and not self.busy:
                self.show_found(found)
        threading.Thread(target=look, daemon=True).start()

    def show_found(self, found, asked=False):
        state, addresses = found
        if (state, addresses) != (self.seen, self.addresses) and addresses:
            self.log(f"Found: {', '.join(addresses)} ({state})", "success" if state == "ready" else "hint")
        self.seen, self.searched, self.addresses = state, True, addresses
        self.show_menu("menu_none")
        typed = self.ip.get().strip()
        if state and len(addresses) == 1 and state != "choose" and (asked or typed in ("", self.filled)):
            self.set_ip(addresses[0])
        elif len(addresses) > 1 and state == "ready" and typed not in addresses:
            self.seen = "choose"
        self.refresh()
        self.connect_by_itself()

    def set_ip(self, address):
        if self.ip.get().strip() != address:
            self.ip.delete(0, "end")
            self.ip.insert(0, address)
        self.filled = address
        self.show_menu()

    def connect_by_itself(self):
        """With the key server on, or without it after a restart of the TV: its key is still in memory."""
        pair = (self.ip.get().strip(), self.passphrase.get().strip())
        if (self.seen == "ready" or self.seen == "key_off" and pair in TV.keys) and pair[0] in self.addresses and is_passphrase(pair[1]) and pair not in (self.failed, self.tried) and not self.tv and not self.busy and (not self.last or self.last in NOTICES | {"ssh_closed", "no_key_server"}):
            self.tried = pair
            self.on_connect()

    # ------------------------------------------------------------ the connection card
    def on_typed(self, event=None):
        if self.busy or (event and event.keysym in ("Return", "KP_Enter", "Tab")):
            return
        pair = (self.ip.get().strip(), self.passphrase.get().strip())
        if self.tv and pair != (self.tv.ip, self.tv.passphrase):
            self.disconnect()
        if self.last in ("need_ip", "need_pass", "bad_passphrase", "no_key_server", "ssh_refused", "ssh_closed", "cancelled") and pair != self.failed:
            self.last = None
        self.refresh()
        self.connect_by_itself()

    def on_pick(self, address):
        if is_address(address):
            self.set_ip(address)
            self.seen = "ready" if self.seen in ("choose", "ready") else self.seen
            self.on_typed()
        else:
            self.show_menu()

    def on_scan(self):
        self.disconnect()
        shared = self.facts.get("address") or ""

        def done(found):
            self.show_found(found, True)
            if not found[1]:
                self.last = None  # the line explains what to check
        self.work("Auto-Scan", lambda: find_tvs(stopped=self.cancelled.is_set, progress=lambda n, of: self.show_progress(f"{n}/{of}"), shared=shared), done)

    def disconnect(self):
        if self.tv:
            self.tv.close()
        self.tv = self.current = self.original = self.tv_exit = None

    def on_connect(self):
        ip, word = self.ip.get().strip(), self.passphrase.get().strip()
        if self.busy or self.closing:
            return
        if not is_address(ip) or not is_passphrase(word):
            self.last = "need_pass" if is_address(ip) else "need_ip"
            return self.refresh()
        self.disconnect()
        if self.result and self.result_of[1] != ip:
            self.result = None  # it belongs to another TV

        def job():
            tv = TV(ip, word, self.log, self.cancelled.is_set)
            tv.connect()
            code, checked = tv.read(), None
            entry = self.backups.keep(tv.id, code, ip, tv.card)
            tv.id = entry["id"]
            if tv.id in self.pending:
                checked, code = tv.check(self.pending[tv.id])
            if self.vpn_seen:
                self.ask_tv_country(tv)
            return tv, code, entry, checked

        def done(result):
            self.tv, self.current, self.original, checked = result
            self.failed = self.tried = None  # after a lost line it may connect once by itself again
            self.log(f"Area code {self.current} ({regions.name(self.current)})", "success")
            if self.result and self.result_of[0] != self.tv.id:
                self.result = None  # another TV has this address now
            if checked:
                wanted = self.pending[self.tv.id]
                self.result, self.result_of = ("checked" if checked == "done" else checked, wanted), (self.tv.id, ip)
                self.last = None if checked == "done" else checked
                if checked in ("done", "same"):
                    self.pending.pop(self.tv.id)
            self.show_choice()

        def failed(key):
            if key in ("bad_passphrase", "ssh_refused"):
                self.failed = (ip, word)
            elif key in ("ssh_closed", "no_key_server"):
                self.tried = None  # a short failure: the next search may try again
        self.vpn_seen = self.vpn_on and self.facts.get("sharing")
        self.work("Test Connection", job, done, failed)

    def ask_tv_country(self, tv):
        """Only while the VPN is shared: which country does the TV itself come out in?"""
        code = tv.country()
        self.events.put(lambda: setattr(self, "tv_exit", code or None))

    # ------------------------------------------------------------ the region card
    def on_choose(self, choice):
        if choice in self.choices:
            self.code.delete(0, "end")
            self.code.insert(0, str(self.choices[choice]))
        self.show_choice()

    def on_apply(self):
        if self.busy or not self.tv or self.current is None:
            return
        code = self.chosen()
        if code is None:
            self.last = "bad_code"
            return self.refresh()
        self.change(code)

    def on_restore(self):
        self.change(self.original["code"], True)

    def question(self, code, restoring):
        name = lambda c: regions.name(c, self.lang)
        values = dict(ip=self.tv.ip, old=self.current, old_name=name(self.current), new=code, new_name=name(code))
        if restoring:
            return self.tr("ask_restore", when=self.original["saved"], from_ip=self.original["ip"], **values)
        own, region, extra = self.original["code"], regions.BY_CODE.get(code), []
        if code != own:  # going back to the TV's own code needs no warnings
            extra += ["ask_listed"] if not region or region.status == regions.LISTED else []
            extra += ["ask_hw"] if code >> 12 != own >> 12 else []
            extra += ["ask_eu"] if (regions.decode(code)[1] or "").endswith("EU") else []
        return self.tr("ask", original=own, **values) + "".join("\n\n• " + self.tr(key) for key in extra)

    def change(self, code, restoring=False):
        if code == self.current and self.tv.id not in self.pending:  # an unfinished change may be written again
            self.last = "already"
            return self.refresh()
        if not self.confirm(self.tr("ask_title"), self.question(code, restoring), icon="warning", default="no"):
            return
        tv = self.tv

        def done(result):
            key, stored = result
            self.result, self.result_of, self.last = (key, code), (tv.id, tv.ip), key
            if key in ("done", "restart", "partial", "unread", "unclear"):
                self.pending[tv.id] = code
            else:
                self.pending.pop(tv.id, None)
            if stored is not None:
                self.current = stored
            if not tv.alive():
                self.disconnect()
            self.show_choice()
            if key in ("done", "restart"):
                self.log(f"The TV now stores {code}", "success")
                self.note("restart_note", code=code)
        self.work(f"Apply region {code}", lambda: tv.write(code), done)

    def on_reboot(self):
        if not self.confirm(self.tr("reboot"), self.tr("ask_reboot"), icon="warning", default="no"):
            return
        tv = self.tv

        def done(_result):
            self.disconnect()
            self.last, self.seen, self.addresses, self.tried, self.searched = "rebooted", None, [], None, False
            self.show_menu("menu_idle")
            self.search_soon(30000)
        self.work("Reboot TV", tv.reboot, done)

    # ------------------------------------------------------------ the VPN card
    def on_vpn_switch(self):
        self.save_settings(vpn=self.vpn_on)
        self.facts_at = 0.0
        if not self.vpn_on and self.last in ("vpn_missing", "vpn_login", "vpn_off", "vpn_downloaded", "vpn_signing", "vpn_stopped", "shared"):
            self.last = None
        self.show_vpn()
        self.after(50, self.fit_to_screen)

    def on_vpn_look(self):
        self.work("Check Current Status", lambda: self.read_facts(True, True), self.show_facts)

    def on_vpn_get(self):
        if self.vpn.cli():  # installed in the meantime
            return self.on_vpn_look()
        if not self.confirm(self.tr("vpn_get"), self.tr("ask_vpn")):
            return

        def done(path):
            os.startfile(path)
            self.last, self.facts_at = "vpn_downloaded", 0.0
        self.work("Install VPN", lambda: self.vpn.download(tempfile.mkdtemp(prefix=DOWNLOADS), lambda share: self.show_progress(f"{share:.0%}")), done)

    def on_vpn_sign(self):
        """The name and password are typed inside Windscribe, never here."""
        path = self.vpn.cli()
        if path:
            os.startfile(path.with_name("Windscribe.exe"))
        self.last, self.facts_at = "vpn_signing" if path else "vpn_missing", 0.0
        self.refresh()

    def on_vpn_share(self):
        if not self.confirm(self.tr("vpn_share"), self.tr("ask_share")):
            return
        place = self.places.get(self.place.get(), self.place.get().strip()) or "best"
        self.save_settings(place=self.place.get())

        def job():
            stopped = self.cancelled.is_set
            kind = sharing.remote_control()
            if kind and not self.ask(lambda: self.confirm(self.tr("vpn_share"), self.tr("ask_remote", kind=kind), icon="warning", default="no")):
                raise Cancelled()
            self.vpn.connect(place)
            seen = vpn.settled(self.log, stopped)
            if not seen:
                raise TVError("country_unknown")
            self.log(f"The VPN comes out in {seen[0]}", "success")
            for attempt in range(4):  # the VPN's connection needs a moment to appear
                try:
                    tunnel, cable = sharing.choose(sharing.adapters(), lambda n: self.ask(lambda: self.pick("ask_tunnel", n)), lambda n: self.ask(lambda: self.pick("ask_cable", n)))
                    break
                except TVError as exc:
                    if exc.key != "share_no_vpn" or exc.detail != "[]" or attempt == 3 or stopped():
                        raise
                    time.sleep(1.5)
            self.log(f"Sharing “{tunnel['name']}” with the TV over “{cable['name']}”")
            notes = sharing.ask_windows("on", tunnel["guid"], cable["guid"], ",".join(dict.fromkeys(seen)), stopped=stopped)
            facts = self.read_facts()
            try:
                if facts.get("address") and sharing.devices(facts["address"], 20, stopped) == []:
                    notes.append("no_device")
            except Cancelled:
                pass  # sharing is already on; only this look was cut short
            return facts, notes

        def done(result):
            facts, notes = result
            for note in notes:
                self.log(problem(note, "en").replace("\n", " "), "warning")
            self.show_facts(facts)
            self.last = notes[0] if notes else "shared"
            self.search_soon()
        self.work("Connect VPN + Share", job, done, lambda _key: setattr(self, "facts_at", 0.0))

    def on_vpn_stop(self):
        def job():
            notes = sharing.ask_windows("off", stopped=self.cancelled.is_set) if sharing.shared() else []
            if self.vpn.cli():
                self.vpn.disconnect()
            return self.read_facts(), notes

        def done(result):
            self.show_facts(result[0])
            self.last = result[1][0] if result[1] else "vpn_stopped"
        self.work("Stop sharing and VPN", job, done, lambda _key: setattr(self, "facts_at", 0.0))

    def on_lan(self):
        def job():
            cables = sharing.cables(sharing.adapters())
            cable = sharing.pick(cables, lambda n: self.ask(lambda: self.pick("ask_cable", n)))
            if not cable:
                raise Cancelled() if cables else TVError("lan_missing")
            if not self.ask(lambda: self.confirm(self.tr("lan"), self.tr("ask_lan", name=cable["name"]), icon="warning", default="no")):
                raise Cancelled()
            sharing.ask_windows("restart", cable["guid"])

        def done(_result):
            self.last, self.facts_at = "lan_done", 0.0
        self.work("Restart LAN", job, done)

    # ------------------------------------------------------------ a newer version
    def look_for_update(self):
        tidy()
        found = update.newer()
        if found:
            self.events.put(lambda: (setattr(self, "new_version", found), self.show_update()))

    def show_update(self):
        if self.new_version:
            self.update_button.configure(text=self.tr("update", version=self.new_version["version"]))
            self.update_button.place(x=26, y=76)

    def on_update(self):
        if self.confirm(NAME, self.tr("ask_update", version=self.new_version["version"])):
            def done(path):
                os.startfile(path)
                self.after(300, self.on_close)
            self.work("Update", lambda: update.fetch(self.new_version, tempfile.mkdtemp(prefix=DOWNLOADS)), done)
