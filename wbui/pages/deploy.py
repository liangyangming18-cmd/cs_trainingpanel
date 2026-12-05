# -*- coding: utf-8 -*-
"""部署页：CS2 路径、文件状态、安装/修复、常驻运行、备份说明。"""

from __future__ import annotations

import tkinter as tk

from ..widgets import Card, ScrollArea, _button, entry, note


class DeployPage:
    def __init__(self, app, parent):
        self.app = app
        pal, fonts = app.pal, app.fonts
        self.frame = ScrollArea(parent, pal)
        self.scroll = self.frame
        root = self.frame.inner
        wrap = tk.Frame(root, bg=pal["bg"])
        wrap.pack(fill="both", expand=True, padx=28, pady=(22, 28))

        tk.Label(wrap, text="部署", bg=pal["bg"], fg=pal["text"],
                 font=fonts.h1).pack(anchor="w")
        tk.Label(wrap, text="把两套模组合并进 game/csgo；要彻底移除请到「清理」页",
                 bg=pal["bg"], fg=pal["text3"], font=fonts.small).pack(anchor="w", pady=(4, 16))

        # 01 路径
        card = Card(wrap, pal, fonts, "CS2 安装位置", "01")
        card.pack(fill="x", pady=(0, 14))
        body = card.body
        tk.Label(body, text="安装目录", bg=pal["card"], fg=pal["text2"],
                 font=fonts.small).pack(anchor="w")
        row = tk.Frame(body, bg=pal["card"])
        row.pack(fill="x", pady=(6, 0))
        self.path_entry = entry(row, pal, fonts, mono=True)
        self.path_entry.pack(side="left", fill="x", expand=True, ipady=5)
        _button(row, "应用", pal, fonts, self.apply_path, "accent", fonts.small,
                padx=14, pady=5).pack(side="left", padx=(8, 0))
        _button(row, "自动探测", pal, fonts, self.detect, "subtle", fonts.small,
                padx=14, pady=5).pack(side="left", padx=(6, 0))
        self.path_note = note(body, "—", pal, fonts, pady=(8, 0))

        # 02 文件状态
        card = Card(wrap, pal, fonts, "文件状态", "02")
        card.pack(fill="x", pady=(0, 14))
        self.file_list = tk.Frame(card.body, bg=pal["card"])
        self.file_list.pack(fill="x")

        # 03 维护
        card = Card(wrap, pal, fonts, "维护操作", "03")
        card.pack(fill="x", pady=(0, 14))
        body = card.body
        acts = tk.Frame(body, bg=pal["card"])
        acts.pack(fill="x")
        _button(acts, "安装 / 更新模组", pal, fonts, self.install, "accent",
                fonts.small, padx=14, pady=5).pack(side="left", padx=(0, 8))
        _button(acts, "一键自检并修复", pal, fonts, self.repair, "normal",
                fonts.small, padx=14, pady=5).pack(side="left", padx=(0, 8))
        _button(acts, "恢复正常在线模式", pal, fonts, self.online, "subtle",
                fonts.small, padx=14, pady=5).pack(side="left")
        note(body, "「安装 / 更新」只覆盖模组文件，不会动 gameinfo.gi 之外的游戏本体；"
                   "已经改过的 cfg 一律保留。每次打开工作台、每次启动游戏前都会自动自检一次。",
             pal, fonts, pady=(8, 10))
        acts2 = tk.Frame(body, bg=pal["card"])
        acts2.pack(fill="x")
        for text, cmd in (("打开 game/csgo", lambda: self.open_target("csgo")),
                          ("打开库存目录", lambda: self.open_target("inventory")),
                          ("创建桌面快捷方式", self.shortcut),
                          ("去清理页彻底移除", lambda: self.app.show_page("clean"))):
            _button(acts2, text, pal, fonts, cmd, "subtle", fonts.tiny,
                    padx=10, pady=4).pack(side="left", padx=(0, 6))

        # 04 常驻
        card = Card(wrap, pal, fonts, "常驻运行", "04")
        card.pack(fill="x", pady=(0, 14))
        body = card.body
        self.persist_state = tk.Label(body, text="检查中…", bg=pal["card"],
                                      fg=pal["text"], font=fonts.bold, anchor="w")
        self.persist_state.pack(anchor="w")
        self.persist_note = note(body, "—", pal, fonts, pady=(4, 8))
        self.persist_actions = tk.Frame(body, bg=pal["card"])
        self.persist_actions.pack(fill="x")
        note(body, "把工作台放进「启动」文件夹：登录 Windows 后由资源管理器自动拉起，"
                   "父进程是 explorer，关掉终端或任何宿主程序都不影响常驻。",
             pal, fonts, pady=(8, 0))

        # 05 备份
        card = Card(wrap, pal, fonts, "原始文件备份", "05")
        card.pack(fill="x")
        self.backup_note = note(card.body, "—", pal, fonts, pady=(0, 0))

        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self):
        pal, fonts = self.app.pal, self.app.fonts
        h, S = self.app.health, self.app.S
        if self.app.root.focus_get() is not self.path_entry:
            self.path_entry.delete(0, "end")
            self.path_entry.insert(0, self.app.paths.get("cs2Root") or "")
        self.path_note.configure(text=(
            f"已识别：{self.app.paths.get('csgo')}" if h.get("found")
            else "未找到 CS2，请手动填写到 Counter-Strike Global Offensive 这一层"))

        for child in self.file_list.winfo_children():
            child.destroy()
        plugins = h.get("plugins") or []
        rows = [
            ("Metamod", h.get("metamod"), "addons/metamod"),
            ("CounterStrikeSharp", h.get("cssharp"), f"v{h.get('cssharpVersion') or '?'}"),
            ("强化 AI 插件", len(plugins) >= 8,
             " / ".join(p for p in plugins if p != "InventorySimulator") or "—"),
            ("InventorySimulator", h.get("invsim"), "plugins/InventorySimulator"),
            ("gamedata", h.get("invsim"), "gamedata/inventory-simulator.json"),
            ("gameinfo.gi", h.get("gameinfo") not in ("online", "suspended"),
             {"offline": "含 metamod + botprofile 覆盖", "boost": "免插件：仅 botprofile 覆盖",
              "skin": "仅挂载 metamod", "suspended": "已挂起（可一键恢复）"}.get(
                 h.get("gameinfo"), "官方原版")),
            ("难度覆盖 vpk", bool(h.get("difficultyVpk")), h.get("difficultyVpk") or "未应用"),
            ("库存来源", True,
             "inventory.cstrike.app" if S.get("skinSource") == "site" else "本地接口"),
            ("wb_match.cfg", h.get("cfg"), "cfg/wb_match.cfg"),
        ]
        for idx, (name, ok, hint) in enumerate(rows):
            row = tk.Frame(self.file_list, bg=pal["card2"] if idx % 2 else pal["card"])
            row.pack(fill="x", pady=1)
            tk.Label(row, text="✓" if ok else "·", bg=row["bg"],
                     fg=pal["ok"] if ok else pal["text3"], font=fonts.bold,
                     width=2).pack(side="left", padx=(8, 0))
            tk.Label(row, text=name, bg=row["bg"], fg=pal["text2"], font=fonts.small,
                     anchor="w", width=24).pack(side="left")
            tk.Label(row, text=hint, bg=row["bg"], fg=pal["text3"], font=fonts.tiny,
                     anchor="w", justify="left", wraplength=820).pack(
                         side="left", padx=(10, 8), pady=5)

        persist = self.app.meta.get("persist") or {}
        installed = bool(persist.get("installed"))
        self.persist_state.configure(text="已设为常驻 · 登录自启" if installed else "未设置常驻",
                                     fg=pal["ok"] if installed else pal["text2"])
        self.persist_note.configure(text=(
            "启动文件夹里已有 CS2 Workbench.lnk，登录 Windows 后自动在后台运行"
            "（由 explorer 拉起，不挂在任何宿主进程下）。" if installed else
            "现在只在你双击 exe 时运行，宿主进程一退出就停。"))
        for child in self.persist_actions.winfo_children():
            child.destroy()
        if installed:
            _button(self.persist_actions, "打开启动文件夹", pal, fonts,
                    lambda: self.open_target("startup"), "subtle", fonts.small,
                    padx=12, pady=5).pack(side="left", padx=(0, 8))
            _button(self.persist_actions, "取消常驻", pal, fonts,
                    lambda: self.persist("remove"), "subtle", fonts.small,
                    padx=12, pady=5).pack(side="left")
        else:
            _button(self.persist_actions, "设为常驻运行", pal, fonts,
                    lambda: self.persist("install"), "accent", fonts.small,
                    padx=12, pady=5).pack(side="left", padx=(0, 8))
            _button(self.persist_actions, "打开启动文件夹", pal, fonts,
                    lambda: self.open_target("startup"), "subtle", fonts.small,
                    padx=12, pady=5).pack(side="left")

        self.backup_note.configure(text=(
            "原始 gameinfo.gi 已备份到 CS2-Workbench\\backup\\gameinfo.original.gi"
            "（仅首次部署时生成）" if h.get("found") else "—"))

    # ------------------------------------------------------------------
    def apply_path(self):
        self.app.act("/api/path", {"cs2Root": self.path_entry.get().strip()},
                     ok="CS2 目录已更新")

    def detect(self):
        self.app.act("/api/detect", {}, ok="已自动定位 CS2")

    def install(self):
        def done(result):
            result = result or {}
            self.app.toast(f"模组已就位：新增 {result.get('written', 0)} 个文件，"
                           f"跳过 {result.get('skipped', 0)} 个")

        self.app.act("/api/install", {}, on_done=done, label="正在安装模组…")

    def repair(self):
        self.app.act("/api/repair", {}, ok="自检完成，缺什么已补齐", label="正在自检…")

    def online(self):
        self.app.act("/api/mode", {"mode": "online"}, ok="已恢复正常在线模式")

    def open_target(self, target):
        self.app.act("/api/open", {"target": target})

    def shortcut(self):
        self.app.act("/api/shortcut", {}, ok="已在桌面创建「CS2 人机对局」")

    def persist(self, action):
        self.app.act("/api/persist", {"action": action},
                     ok="已设为常驻运行，正在交给独立进程接管…" if action == "install"
                     else "已移除开机自启")
