# -*- coding: utf-8 -*-
"""原生窗口主程序：导航、刷新、操作调度、主题切换。"""

from __future__ import annotations

import ctypes
import json
import os
import threading
import tkinter as tk
import traceback
from pathlib import Path

import server

from . import theme
from .widgets import Dialog, Fonts, _button, setup_style

NAV = [
    ("overview", "01", "概览"),
    ("match", "02", "对局"),
    ("skins", "03", "换肤"),
    ("deploy", "04", "部署"),
    ("clean", "05", "清理"),
    ("logs", "06", "日志"),
    ("settings", "07", "设置"),
]

UI_PREF = server.HOME_DIR / "ui.json"


def _load_pref() -> dict:
    try:
        data = json.loads(UI_PREF.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _save_pref(data: dict) -> None:
    try:
        UI_PREF.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


class WorkbenchApp:
    def __init__(self, plugin_port: int, startup):
        self.plugin_port = plugin_port
        self._startup = startup
        self.pref = _load_pref()
        self.theme_mode = str(self.pref.get("theme") or "auto")
        self.mode = theme.resolve(self.theme_mode)
        self.pal = theme.palette(self.mode)

        self._busy = False
        self._dirty_after = None
        self._toast_seq = 0
        self.snap: dict | None = None
        self.S: dict = {}
        self.meta: dict = {}
        self.health: dict = {}
        self.paths: dict = {}
        self.pages: dict = {}
        self.current = os.environ.get("WB_UI_PAGE", "overview")

        self._enable_dpi()
        self.root = tk.Tk()
        self.root.title(f"CS2 Workbench v{server.APP_VERSION}")
        self.root.configure(bg=self.pal["bg"])
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        w, h = min(1420, sw - 120), min(900, sh - 90)
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 2)
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.root.minsize(1080, 680)
        self.root.protocol("WM_DELETE_WINDOW", self.request_quit)
        self._set_icon()

        self.fonts = Fonts(self.root)
        setup_style(self.root, self.pal, self.fonts)

        self._build_shell()
        self._show_splash()
        self.root.after(80, self._boot)
        if os.environ.get("WB_UI_DEBUG"):
            self.root.after(1200, self._dump_geometry)
        if os.environ.get("WB_UI_SMOKE"):
            self.root.after(1800, self._smoke)

    # ---------------------------------------------------------------- 外观
    def _smoke(self):
        """开发自检：把所有页面过一遍、切一次主题，出错就写进 _ui_smoke.txt。"""
        import traceback

        lines = []
        try:
            for key in ("overview", "match", "skins", "deploy", "clean", "logs", "settings"):
                self.show_page(key)
                self.root.update()
                pg = self.pages[key]
                extra = ""
                if key == "match":
                    wrap = pg.frame.inner.winfo_children()[0]
                    mg = pg.map_grid
                    extra = (f" wrap={wrap.winfo_width()} wrapreq={wrap.winfo_reqwidth()}"
                             f" map={mg.winfo_width()} mapreq={mg.winfo_reqwidth()}"
                             f" cell={pg.map_cells['de_mirage'][0].winfo_width()}"
                             f" cellx={pg.map_cells['de_mirage'][0].winfo_rootx()}")
                lines.append(f"page {key} ok canvas={pg.frame.canvas.winfo_width()} "
                             f"inner={pg.frame.inner.winfo_width()} "
                             f"req={pg.frame.inner.winfo_reqwidth()} win={self.root.winfo_width()}"
                             + extra)
            self.set_theme("light")
            self.root.update()
            lines.append("theme light ok")
            for key in ("overview", "skins", "settings"):
                self.show_page(key)
                self.root.update()
                lines.append(f"light {key} ok")
            self.set_theme("dark")
            self.root.update()
            lines.append("theme dark ok")
        except Exception:  # noqa: BLE001
            lines.append(traceback.format_exc())
        (Path(server.HOME_DIR) / "_ui_smoke.txt").write_text("\n".join(lines), encoding="utf-8")
        self.root.after(300, self._quit_now)

    def _dump_geometry(self):
        try:
            info = (f"{self.root.winfo_width()}x{self.root.winfo_height()} "
                    f"screen={self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()} "
                    f"scaling={self.root.tk.call('tk', 'scaling')} "
                    f"dpi={self.root.winfo_fpixels('1i')}")
            (Path(server.HOME_DIR) / "_ui_geom.txt").write_text(info, encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    def _enable_dpi(self):
        """让窗口按真实像素绘制：否则 125% 缩放下整个界面会被拉伸发糊。"""
        if os.name != "nt":
            return
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:  # noqa: BLE001
                pass

    def _set_icon(self):
        for cand in (server.RES_DIR / "app.ico", server.APP_DIR / "app.ico",
                     Path(__file__).resolve().parent.parent / "build" / "app.ico"):
            if cand.is_file():
                try:
                    self.root.iconbitmap(str(cand))
                    return
                except Exception:  # noqa: BLE001
                    continue

    def _build_shell(self):
        pal, fonts = self.pal, self.fonts
        for child in self.root.winfo_children():
            child.destroy()

        self.rail = tk.Frame(self.root, bg=pal["bg2"], width=236)
        self.rail.pack(side="left", fill="y")
        self.rail.pack_propagate(False)

        self.main = tk.Frame(self.root, bg=pal["bg"])
        self.main.pack(side="left", fill="both", expand=True)

        self.topbar = tk.Frame(self.main, bg=pal["bg2"], height=56)
        self.topbar.pack(fill="x")
        self.topbar.pack_propagate(False)

        self.content = tk.Frame(self.main, bg=pal["bg"])
        self.content.pack(fill="both", expand=True)

        self.actionbar = tk.Frame(self.main, bg=pal["bg2"], height=56)
        self.actionbar.pack(fill="x", side="bottom")
        self.actionbar.pack_propagate(False)

        self._build_rail()
        self._build_topbar()
        self._build_actionbar()

    def _build_rail(self):
        pal, fonts = self.pal, self.fonts
        brand = tk.Frame(self.rail, bg=pal["bg2"])
        brand.pack(fill="x", padx=18, pady=(20, 16))
        mark = tk.Canvas(brand, width=40, height=40, bg=pal["bg2"], highlightthickness=0, bd=0)
        mark.create_rectangle(2, 2, 38, 38, outline=pal["text"], width=2)
        mark.create_text(20, 20, text="CS2", fill=pal["text"], font=self.fonts.small)
        mark.pack(side="left")
        txt = tk.Frame(brand, bg=pal["bg2"])
        txt.pack(side="left", padx=(10, 0))
        tk.Label(txt, text="Workbench", bg=pal["bg2"], fg=pal["text"],
                 font=fonts.bold, anchor="w").pack(fill="x")
        tk.Label(txt, text=f"v{server.APP_VERSION}", bg=pal["bg2"], fg=pal["text3"],
                 font=fonts.tiny, anchor="w").pack(fill="x")

        self.nav_buttons: dict[str, tk.Button] = {}
        nav = tk.Frame(self.rail, bg=pal["bg2"])
        nav.pack(fill="x", pady=(6, 0))
        for key, no, label in NAV:
            btn = tk.Button(nav, text=f"{no}    {label}", font=fonts.body, anchor="w",
                            bg=pal["bg2"], fg=pal["text2"], activebackground=pal["card"],
                            activeforeground=pal["text"], relief="flat", bd=0,
                            highlightthickness=0, padx=20, pady=9, cursor="hand2",
                            takefocus=0, command=lambda k=key: self.show_page(k))
            btn.pack(fill="x", padx=8, pady=1)
            self.nav_buttons[key] = btn

        foot = tk.Frame(self.rail, bg=pal["bg2"])
        foot.pack(side="bottom", fill="x", padx=18, pady=16)
        row = tk.Frame(foot, bg=pal["bg2"])
        row.pack(fill="x")
        self.rail_dot = tk.Canvas(row, width=9, height=9, bg=pal["bg2"],
                                  highlightthickness=0, bd=0)
        self.rail_dot.pack(side="left")
        self.rail_health = tk.Label(row, text="正在检测环境…", bg=pal["bg2"], fg=pal["text2"],
                                    font=fonts.small, anchor="w")
        self.rail_health.pack(side="left", padx=(8, 0))
        self.rail_path = tk.Label(foot, text="—", bg=pal["bg2"], fg=pal["text3"],
                                  font=fonts.tiny, anchor="w", justify="left",
                                  wraplength=200)
        self.rail_path.pack(fill="x", pady=(6, 0))

    def _build_topbar(self):
        pal, fonts = self.pal, self.fonts
        left = tk.Frame(self.topbar, bg=pal["bg2"])
        left.pack(side="left", padx=22)
        tk.Label(left, text="CS2 Workbench", bg=pal["bg2"], fg=pal["text3"],
                 font=fonts.small).pack(side="left")
        tk.Label(left, text="›", bg=pal["bg2"], fg=pal["text3"],
                 font=fonts.small).pack(side="left", padx=8)
        self.crumb = tk.Label(left, text="概览", bg=pal["bg2"], fg=pal["text"],
                              font=fonts.small)
        self.crumb.pack(side="left")

        right = tk.Frame(self.topbar, bg=pal["bg2"])
        right.pack(side="right", padx=22)
        self.tag_mode = tk.Label(right, text="—", bg=pal["card2"], fg=pal["text2"],
                                 font=fonts.small, padx=10, pady=3)
        self.tag_mode.pack(side="right")
        self.tag_diff = tk.Label(right, text="—", bg=pal["bg2"], fg=pal["text3"],
                                 font=fonts.small, padx=10, pady=3)
        self.tag_diff.pack(side="right", padx=(0, 8))

    def _build_actionbar(self):
        pal, fonts = self.pal, self.fonts
        left = tk.Frame(self.actionbar, bg=pal["bg2"])
        left.pack(side="left", padx=22)
        self.ab_mode = tk.Label(left, text="离线人机", bg=pal["bg2"], fg=pal["text"],
                                font=fonts.bold)
        self.ab_mode.pack(anchor="w")
        self.ab_meta = tk.Label(left, text="—", bg=pal["bg2"], fg=pal["text3"],
                                font=fonts.tiny)
        self.ab_meta.pack(anchor="w")

        right = tk.Frame(self.actionbar, bg=pal["bg2"])
        right.pack(side="right", padx=22)
        self.save_state = tk.Label(right, text="已保存", bg=pal["bg2"], fg=pal["text3"],
                                   font=fonts.small)
        self.save_state.pack(side="left", padx=(0, 14))
        _button(right, "退出", pal, fonts, self.request_quit, "subtle", fonts.small,
                padx=14, pady=5).pack(side="left", padx=(0, 8))
        _button(right, "写入 cfg", pal, fonts, self.save_cfg, "normal", fonts.small,
                padx=14, pady=5).pack(side="left")

    # ---------------------------------------------------------------- 启动
    def _show_splash(self):
        pal, fonts = self.pal, self.fonts
        self.splash = tk.Frame(self.content, bg=pal["bg"])
        self.splash.place(relx=0.5, rely=0.45, anchor="center")
        tk.Label(self.splash, text="CS2 WORKBENCH", bg=pal["bg"], fg=pal["text3"],
                 font=fonts.small).pack()
        tk.Label(self.splash, text="正在检查运行环境…", bg=pal["bg"], fg=pal["text"],
                 font=fonts.hero).pack(pady=(8, 6))
        self.splash_hint = tk.Label(self.splash, text="首次启动会解出模组包，约 10–20 秒",
                                    bg=pal["bg"], fg=pal["text3"], font=fonts.small)
        self.splash_hint.pack()

    def _boot(self):
        def work():
            err = ""
            try:
                self._startup()
            except Exception:  # noqa: BLE001
                err = traceback.format_exc()
            try:
                snap = server.snapshot()
            except Exception:  # noqa: BLE001
                snap = None
                err = err or traceback.format_exc()
            self.root.after(0, lambda: self._booted(snap, err))

        threading.Thread(target=work, name="wb-boot", daemon=True).start()

    def _booted(self, snap, err):
        pal, fonts = self.pal, self.fonts
        if snap is None:
            try:
                self.splash.destroy()
            except Exception:  # noqa: BLE001
                pass
            box = tk.Frame(self.content, bg=pal["bg"])
            box.place(relx=0.5, rely=0.45, anchor="center")
            tk.Label(box, text="环境读取失败", bg=pal["bg"], fg=pal["bad"],
                     font=fonts.h1).pack()
            tk.Label(box, text=(err or "未知错误")[-900:], bg=pal["bg"], fg=pal["text3"],
                     font=fonts.mono, justify="left", wraplength=760).pack(pady=10)
            _button(box, "重试", pal, fonts, self.reboot, "accent").pack(pady=6)
            return
        try:
            self.splash.destroy()
        except Exception:  # noqa: BLE001
            pass
        # 先灌数据再建页面：页面的芯片/地图格子是在构造时按 META 生成的
        self.apply_snapshot(snap)
        self._build_pages()
        self.apply_snapshot(snap)
        self.show_page(self.current)

    def _build_pages(self):
        from .pages import clean, deploy, logs, match, overview, settings, skins

        for child in self.content.winfo_children():
            child.destroy()
        self.pages = {
            "overview": overview.OverviewPage(self, self.content),
            "match": match.MatchPage(self, self.content),
            "skins": skins.SkinsPage(self, self.content),
            "deploy": deploy.DeployPage(self, self.content),
            "clean": clean.CleanPage(self, self.content),
            "logs": logs.LogsPage(self, self.content),
            "settings": settings.SettingsPage(self, self.content),
        }

    def reboot(self):
        for child in self.content.winfo_children():
            child.destroy()
        self._show_splash()
        self.root.after(60, self._boot)

    # ---------------------------------------------------------------- 数据
    def apply_snapshot(self, snap: dict | None):
        if not snap:
            return
        self.snap = snap
        self.S = snap.get("state") or {}
        self.meta = snap.get("meta") or {}
        self.health = snap.get("health") or {}
        self.paths = snap.get("paths") or {}
        if snap.get("detectedSteamId") and not self.S.get("steamId"):
            self.S["steamId"] = snap["detectedSteamId"]
        self._paint_rail()
        self._paint_topbar()
        self._paint_actionbar()
        for page in self.pages.values():
            try:
                page.refresh()
            except Exception:  # noqa: BLE001
                traceback.print_exc()

    def _paint_rail(self):
        h = self.health
        ok = h.get("found") and h.get("metamod") and h.get("cssharp")
        state = "ok" if ok and h.get("invsim") else ("warn" if ok else "bad")
        colors = {"ok": self.pal["ok"], "warn": self.pal["warn"], "bad": self.pal["bad"]}
        self.rail_dot.delete("all")
        self.rail_dot.create_oval(1, 1, 8, 8, fill=colors[state], outline="")
        text = ("环境就绪" if h.get("invsim") else "缺少换肤插件") if ok else \
               ("模组未部署" if h.get("found") else "未找到 CS2")
        self.rail_health.configure(text=text)
        path = self.paths.get("csgo") or "未定位安装目录"
        if len(path) > 62:
            path = "…" + path[-60:]
        self.rail_path.configure(text=path)

    def _paint_topbar(self):
        modes = self.meta.get("modes") or {}
        diff = self.meta.get("difficulty") or {}
        self.tag_mode.configure(text=(modes.get(self.S.get("mode")) or {}).get("label")
                                or self.S.get("mode") or "—")
        self.tag_diff.configure(text=(diff.get(self.S.get("difficulty"))
                                     or self.S.get("difficulty") or "—") + " 难度")

    def _paint_actionbar(self):
        modes = self.meta.get("modes") or {}
        gm = self.meta.get("gamemodes") or {}
        diff = self.meta.get("difficulty") or {}
        m = self.S.get("match") or {}
        self.ab_mode.configure(text=(modes.get(self.S.get("mode")) or {}).get("label")
                               or self.S.get("mode") or "—")
        self.ab_meta.configure(text=(
            f"{m.get('map','—')} · {(gm.get(m.get('gamemode')) or {}).get('label') or m.get('gamemode','—')}"
            f" · {diff.get(self.S.get('difficulty')) or self.S.get('difficulty','—')}"
            f" · -insecure · v{server.APP_VERSION}"))

    def set_save(self, text, bad=False):
        self.save_state.configure(text=text,
                                  fg=self.pal["bad"] if bad else
                                  (self.pal["accent"] if "中" in text else self.pal["text3"]))

    # ---------------------------------------------------------------- 操作
    def act(self, route, payload=None, ok=None, on_done=None, label="处理中…"):
        if self._busy:
            self.toast("上一个操作还没结束，请稍等", True)
            return
        self._busy = True
        self.set_save(label)

        def work():
            try:
                data = server.dispatch(route, payload or {})
                err = ""
            except Exception as exc:  # noqa: BLE001
                data, err = None, str(exc)
            self.root.after(0, lambda: self._done(data, err, ok, on_done))

        threading.Thread(target=work, name="wb-act", daemon=True).start()

    def _done(self, data, err, ok, on_done):
        self._busy = False
        self.set_save("已保存")
        if err:
            self.toast(err, True)
            return
        self.apply_snapshot((data or {}).get("state"))
        if ok:
            self.toast(ok)
        if on_done:
            try:
                on_done((data or {}).get("result"))
            except Exception:  # noqa: BLE001
                traceback.print_exc()

    def mark_dirty(self):
        self.set_save("保存中…")
        if self._dirty_after:
            try:
                self.root.after_cancel(self._dirty_after)
            except Exception:  # noqa: BLE001
                pass
        self._dirty_after = self.root.after(460, lambda: self.save_match(silent=True))

    def save_match(self, silent=False):
        page = self.pages.get("match")
        if not page:
            return
        self.act("/api/match", {"match": page.collect(), "aim": self.S.get("aim"),
                                "nades": self.S.get("nades")},
                 ok=None if silent else "已写入 cfg/wb_match.cfg")

    def save_cfg(self):
        self.save_match(silent=False)

    # ---------------------------------------------------------------- 页面
    def show_page(self, key: str):
        if key not in self.pages:
            return
        self.current = key
        for name, btn in getattr(self, "nav_buttons", {}).items():
            on = name == key
            btn.configure(bg=self.pal["card2"] if on else self.pal["bg2"],
                          fg=self.pal["text"] if on else self.pal["text2"])
        for name, page in self.pages.items():
            if name == key:
                page.frame.pack(fill="both", expand=True)
            else:
                page.frame.pack_forget()
        labels = {k: label for k, _no, label in NAV}
        self.crumb.configure(text=labels.get(key, key))
        try:
            self.pages[key].refresh()
            self.pages[key].scroll.to_top()
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    # ---------------------------------------------------------------- 杂项
    def set_theme(self, mode: str):
        self.theme_mode = mode
        self.pref["theme"] = mode
        _save_pref(self.pref)
        self.mode = theme.resolve(mode)
        self.pal = theme.palette(self.mode)
        self.fonts = Fonts(self.root)
        setup_style(self.root, self.pal, self.fonts)
        self.root.configure(bg=self.pal["bg"])
        current = self.current
        self.pages = {}
        self._build_shell()
        self.apply_snapshot(self.snap)
        self._build_pages()
        self.apply_snapshot(self.snap)
        self.show_page(current)

    def dialog(self, title: str, text: str, mono: bool = True):
        Dialog(self, title, text, mono=mono)

    def toast(self, msg: str, bad: bool = False):
        pal, fonts = self.pal, self.fonts
        if not hasattr(self, "_toast_host") or not self._toast_host.winfo_exists():
            self._toast_host = tk.Frame(self.root, bg=pal["bg"])
            self._toast_host.place(relx=1.0, rely=1.0, anchor="se", x=-20, y=-68)
        self._toast_seq += 1
        box = tk.Frame(self._toast_host, bg=pal["badBg"] if bad else pal["card2"],
                       highlightbackground=pal["bad"] if bad else pal["stroke"],
                       highlightthickness=1)
        box.pack(fill="x", pady=(0, 8))
        tk.Frame(box, bg=pal["bad"] if bad else pal["accent"], width=3).pack(side="left", fill="y")
        tk.Label(box, text=msg, bg=box["bg"], fg=pal["text"], font=fonts.small,
                 justify="left", wraplength=420, padx=12, pady=9).pack(side="left")
        self.root.after(5200 if bad else 3200, box.destroy)

    def request_quit(self):
        try:
            self.root.after(0, self._quit_now)
        except Exception:  # noqa: BLE001
            pass

    def _quit_now(self):
        try:
            self.root.destroy()
        except Exception:  # noqa: BLE001
            pass

    def run(self):
        self.root.mainloop()
