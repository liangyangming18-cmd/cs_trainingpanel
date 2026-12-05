# -*- coding: utf-8 -*-
"""设置页：外观、版本更新 / 回退、关于。"""

from __future__ import annotations

import tkinter as tk

import server

from ..widgets import Card, Progress, ScrollArea, Segmented, _button, note


def fmt_size(num) -> str:
    try:
        n = float(num or 0)
    except (TypeError, ValueError):
        return ""
    if not n:
        return ""
    return f"{n / 1048576:.1f} MB" if n > 1048576 else f"{round(n / 1024)} KB"


class SettingsPage:
    def __init__(self, app, parent):
        self.app = app
        pal, fonts = app.pal, app.fonts
        self.update_data = None
        self.loading = False
        self.install: dict | None = None
        self._poll_after = None

        self.frame = ScrollArea(parent, pal)
        self.scroll = self.frame
        root = self.frame.inner
        wrap = tk.Frame(root, bg=pal["bg"])
        wrap.pack(fill="both", expand=True, padx=28, pady=(22, 28))

        tk.Label(wrap, text="设置", bg=pal["bg"], fg=pal["text"],
                 font=fonts.h1).pack(anchor="w")
        tk.Label(wrap, text="界面外观、版本更新与回退，都放在这一页", bg=pal["bg"],
                 fg=pal["text3"], font=fonts.small).pack(anchor="w", pady=(4, 16))

        # 01 外观
        card = Card(wrap, pal, fonts, "外观", "01")
        card.pack(fill="x", pady=(0, 14))
        body = card.body
        tk.Label(body, text="界面主题    自动 = 跟随 Windows 明暗", bg=pal["card"],
                 fg=pal["text2"], font=fonts.small).pack(anchor="w")
        self.theme_seg = Segmented(body, pal, fonts,
                                   [("auto", "自动"), ("light", "浅色"), ("dark", "深色")],
                                   value=app.theme_mode, on_pick=app.set_theme)
        self.theme_seg.pack(anchor="w", pady=(8, 4))
        self.theme_note = tk.Label(body, text="—", bg=pal["card"], fg=pal["text3"],
                                   font=fonts.small, anchor="w")
        self.theme_note.pack(anchor="w")

        # 02 版本
        card = Card(wrap, pal, fonts, "版本", "02")
        card.pack(fill="x", pady=(0, 14))
        body = card.body
        hero = tk.Frame(body, bg=pal["card"])
        hero.pack(fill="x")
        left = tk.Frame(hero, bg=pal["card"])
        left.pack(side="left")
        tk.Label(left, text="当前版本", bg=pal["card"], fg=pal["text3"],
                 font=fonts.tiny).pack(anchor="w")
        tk.Label(left, text=f"v{server.APP_VERSION}", bg=pal["card"], fg=pal["text"],
                 font=fonts.mono_big).pack(anchor="w", pady=(2, 2))
        self.relation = tk.Label(left, text="尚未检查更新", bg=pal["card"],
                                 fg=pal["text3"], font=fonts.small)
        self.relation.pack(anchor="w")
        right = tk.Frame(hero, bg=pal["card"])
        right.pack(side="right")
        _button(right, "打开仓库", pal, fonts,
                lambda: self.app.act("/api/open-url", {"url": server.APP_REPO_URL}),
                "subtle", fonts.small, padx=12, pady=5).pack(side="right", padx=(8, 0))
        _button(right, "检查更新", pal, fonts, self.check_update, "accent",
                fonts.small, padx=12, pady=5).pack(side="right")

        self.notes_box = tk.Frame(body, bg=pal["card2"])
        self.notes_head = tk.Label(self.notes_box, text="—", bg=pal["card2"],
                                   fg=pal["text2"], font=fonts.small, anchor="w")
        self.notes_head.pack(fill="x", padx=12, pady=(10, 4))
        self.notes_body = tk.Label(self.notes_box, text="", bg=pal["card2"],
                                   fg=pal["text3"], font=fonts.small, anchor="w",
                                   justify="left", wraplength=1080)
        self.notes_body.pack(fill="x", padx=12, pady=(0, 10))
        _button(self.notes_box, "查看完整说明", pal, fonts, self.show_notes, "subtle",
                fonts.tiny, padx=10, pady=3).pack(anchor="e", padx=12, pady=(0, 10))

        self.install_box = tk.Frame(body, bg=pal["card2"])
        head = tk.Frame(self.install_box, bg=pal["card2"])
        head.pack(fill="x", padx=12, pady=(10, 6))
        self.install_title = tk.Label(head, text="准备中…", bg=pal["card2"],
                                      fg=pal["text"], font=fonts.small)
        self.install_title.pack(side="left")
        self.install_pct = tk.Label(head, text="0%", bg=pal["card2"], fg=pal["text3"],
                                    font=fonts.mono_sm)
        self.install_pct.pack(side="right")
        self.install_bar = Progress(self.install_box, pal, width=1080)
        self.install_bar.pack(fill="x", padx=12)
        self.install_note = tk.Label(self.install_box, text="—", bg=pal["card2"],
                                     fg=pal["text3"], font=fonts.tiny, anchor="w")
        self.install_note.pack(fill="x", padx=12, pady=(6, 10))

        note(body, "列表里点「升级并安装」或「回退并安装」，工作台会自己下载、替换 exe 再重启，"
                   "不用手动拷文件；运行数据（state.json / ledger.json）不受影响。",
             pal, fonts, pady=(12, 0))

        # 03 历史版本
        card = Card(wrap, pal, fonts, "历史版本 / 回退", "")
        card.pack(fill="x", pady=(0, 14))
        body = card.body
        self.version_count = tk.Label(body, text="—", bg=pal["card"], fg=pal["text3"],
                                      font=fonts.tiny, anchor="w")
        self.version_count.pack(anchor="w")
        note(body, "列表来自仓库 Release。标 CURRENT 的就是你现在这版；点按钮会直接下载对应版本、"
                   "替换当前程序并重启。", pal, fonts, pady=(4, 10))
        self.version_list = tk.Frame(body, bg=pal["card"])
        self.version_list.pack(fill="x")

        # 04 关于
        card = Card(wrap, pal, fonts, "关于", "03")
        card.pack(fill="x")
        self.about = tk.Frame(card.body, bg=pal["card"])
        self.about.pack(fill="x")

        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self):
        pal, fonts = self.app.pal, self.app.fonts
        meta = self.app.meta
        mode = self.app.theme_mode
        effective = self.app.mode
        self.theme_seg.set(mode)
        self.theme_note.configure(text=(
            f"当前：跟随系统（现在是{'浅色' if effective == 'light' else '深色'}）"
            if mode == "auto" else f"当前：固定{'浅色' if effective == 'light' else '深色'}"))

        d = self.update_data
        if self.loading:
            text, color = "正在查询仓库…", pal["text3"]
        elif not d:
            text, color = "尚未检查更新", pal["text3"]
        elif not d.get("ok"):
            text, color = f"检查失败：{d.get('error') or '网络不可用'}", pal["warn"]
        elif not d.get("latest"):
            text, color = "仓库里还没有发布版本", pal["warn"]
        elif d.get("newer"):
            text, color = f"有新版本 {d['latest']['tag']}（{d['latest'].get('published')}）可下载", pal["accent"]
        else:
            text, color = f"已是最新（仓库最新 {d['latest']['tag']}）", pal["ok"]
        self.relation.configure(text=text, fg=color)

        latest = (d or {}).get("latest") if d and d.get("ok") else None
        if latest and latest.get("notes"):
            self.notes_box.pack(fill="x", pady=(12, 0), before=self.version_list)
            self.notes_head.configure(
                text=f"{latest.get('tag')} · {latest.get('name')} · {latest.get('published')}")
            body = (latest.get("notes") or "").strip().splitlines()
            self.notes_body.configure(text="\n".join(body[:6]) + ("…" if len(body) > 6 else ""))
        else:
            self.notes_box.pack_forget()

        if self.install and self.install.get("state") not in ("idle", None):
            self._paint_install(self.install)
            self.install_box.pack(fill="x", pady=(12, 0), before=self.version_list)
        else:
            self.install_box.pack_forget()

        # 版本列表
        for child in self.version_list.winfo_children():
            child.destroy()
        versions = ((d or {}).get("versions") or []) if d and d.get("ok") else []
        self.version_count.configure(text=f"{len(versions)} 个版本" if versions else "—")
        if not versions:
            tk.Label(self.version_list, text="还没读到版本列表。仓库发布后，这里会列出可回退的版本。",
                     bg=pal["card"], fg=pal["text3"], font=fonts.small).pack(pady=8)
        for idx, ver in enumerate(versions):
            row = tk.Frame(self.version_list, bg=pal["card2"] if idx % 2 else pal["card"])
            row.pack(fill="x", pady=1)
            inner = tk.Frame(row, bg=row["bg"])
            inner.pack(side="left", fill="x", expand=True, padx=12, pady=8)
            relation = ver.get("relation")
            tag = {"current": "CURRENT", "newer": "新版"}.get(relation, "可回退")
            tk.Label(inner, text=f"{ver.get('tag')}    {tag}", bg=row["bg"],
                     fg=pal["accent"] if relation == "current" else pal["text"],
                     font=fonts.mono_sm, anchor="w").pack(anchor="w")
            assets = ver.get("assets") or []
            exe = next((a for a in assets if str(a.get("name", "")).lower().endswith(".exe")),
                       assets[0] if assets else None)
            sub = (ver.get("published") or "—") + (
                f" · {exe.get('name')} {fmt_size(exe.get('size'))}" if exe
                else " · 该版本没上传 exe")
            tk.Label(inner, text=sub, bg=row["bg"], fg=pal["text3"], font=fonts.tiny,
                     anchor="w").pack(anchor="w", pady=(2, 0))
            btns = tk.Frame(row, bg=row["bg"])
            btns.pack(side="right", padx=12)
            _button(btns, "发布页", pal, fonts,
                    lambda _t=None, page=ver.get("page") or "": self.app.act(
                        "/api/open-url", {"url": page}), "subtle", fonts.tiny,
                    padx=10, pady=4).pack(side="right", padx=(6, 0))
            if exe:
                label = ("重新安装" if relation == "current" else
                         ("升级并安装" if relation == "newer" else "回退并安装"))
                _button(btns, label, pal, fonts,
                        lambda tag=ver.get("tag"): self.install_version(tag),
                        "subtle" if relation == "current" else "accent",
                        fonts.tiny, padx=10, pady=4).pack(side="right")

        # 关于
        for child in self.about.winfo_children():
            child.destroy()
        rows = [
            ("工作台版本", f"v{server.APP_VERSION}" + ("（单文件 exe）" if server.FROZEN
                                                     else "（源码运行）")),
            ("界面", "原生 Windows 窗口（Tk，无浏览器 / 无 WebView2）"),
            ("代码仓库", server.APP_REPO_URL),
            ("发布页面", server.APP_RELEASES_URL),
            ("工作台目录", str(server.HOME_DIR)),
            ("模组包", str(server.PKG_BOT)),
            ("游戏目录", self.app.paths.get("csgo") or "未定位"),
        ]
        for key, value in rows:
            row = tk.Frame(self.about, bg=pal["card"])
            row.pack(fill="x", pady=2)
            tk.Label(row, text=key, bg=pal["card"], fg=pal["text3"], font=fonts.small,
                     width=12, anchor="w").pack(side="left")
            tk.Label(row, text=value, bg=pal["card"], fg=pal["text2"], font=fonts.mono_sm,
                     anchor="w", justify="left", wraplength=880).pack(side="left", padx=(10, 0))

    # ------------------------------------------------------------------
    def check_update(self):
        if self.loading:
            return
        self.loading = True
        self.refresh()

        def done(result):
            self.loading = False
            self.update_data = result or {"ok": False, "error": "返回数据异常"}
            self.refresh()
            d = self.update_data
            if d.get("ok") and d.get("newer"):
                self.app.toast(f"有新版 {d['latest']['tag']}，可在「历史版本」安装")
            elif d.get("ok") and d.get("latest"):
                self.app.toast("已是最新版本")
            else:
                self.app.toast(d.get("error") or "仓库里还没有发布版本", True)

        self.app.act("/api/update/check", {}, on_done=done, label="正在查询仓库…")

    def show_notes(self):
        latest = ((self.update_data or {}).get("latest") or {})
        text = latest.get("notes") or "这个版本没有发布说明"
        self.app.dialog(f"{latest.get('tag') or ''} 发布说明", text)

    def install_version(self, tag):
        def done(result):
            if not result:
                return
            self.install = {"state": "fetching", "tag": tag, "pct": 0,
                            "msg": f"正在准备 {tag}…"}
            self.refresh()
            self.app.toast(f"正在准备 {tag}，下载完成后会自己重启")
            self._poll()

        self.app.act("/api/update/install", {"tag": tag}, on_done=done,
                     label=f"正在准备 {tag}…")

    def _poll(self):
        progress = server.install_progress()
        if progress.get("state") != "idle":
            self.install = progress
            self.refresh()
            if progress.get("state") == "error":
                self.app.toast(progress.get("error") or "安装失败", True)
                return
            if progress.get("state") == "done":
                self.app.toast("已切换到新版本，程序正在重启…")
                return
        self._poll_after = self.app.root.after(700, self._poll)

    def _paint_install(self, p):
        pal, fonts = self.app.pal, self.app.fonts
        state = p.get("state") or ""
        tag = p.get("tag") or ""
        titles = {"fetching": f"正在准备 {tag}", "downloading": f"正在下载 {tag}",
                  "verifying": f"正在校验 {tag}", "switching": f"正在切换到 {tag}",
                  "done": f"已切换到 {tag}", "error": f"安装 {tag} 失败"}
        self.install_title.configure(text=titles.get(state, p.get("msg") or "处理中…"))
        pct = max(0, min(100, int(p.get("pct") or 0)))
        self.install_pct.configure(text=f"{pct}%" if state in
                                   ("downloading", "verifying", "switching", "done") else "")
        self.install_bar.set(pct, bad=(state == "error"))
        if state == "downloading" and p.get("total"):
            text = f"{fmt_size(p.get('got'))} / {fmt_size(p.get('total'))}"
        elif state == "error":
            text = p.get("error") or "下载或替换失败，可到发布页手动下载"
        elif state == "done":
            text = "新版本正在启动，本窗口会自动关闭…"
        else:
            text = p.get("msg") or ""
        self.install_note.configure(text=text, fg=pal["bad"] if state == "error" else pal["text3"])
