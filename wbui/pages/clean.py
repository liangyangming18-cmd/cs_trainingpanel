# -*- coding: utf-8 -*-
"""清理页：当前环境、一键删除、修复官匹、重新导入、台账清单。"""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

from ..widgets import Card, ScrollArea, _button, note


class CleanPage:
    def __init__(self, app, parent):
        self.app = app
        pal, fonts = app.pal, app.fonts
        self.frame = ScrollArea(parent, pal)
        self.scroll = self.frame
        root = self.frame.inner
        wrap = tk.Frame(root, bg=pal["bg"])
        wrap.pack(fill="both", expand=True, padx=28, pady=(22, 28))

        tk.Label(wrap, text="还原与清理", bg=pal["bg"], fg=pal["text"],
                 font=fonts.h1).pack(anchor="w")
        tk.Label(wrap, text="打官方匹配前先清一遍：只删模组新增的东西，游戏本体文件一个不动",
                 bg=pal["bg"], fg=pal["text3"], font=fonts.small).pack(anchor="w", pady=(4, 16))

        # 当前环境
        card = Card(wrap, pal, fonts, "当前环境", "!")
        card.pack(fill="x", pady=(0, 14))
        body = card.body
        self.clean_title = tk.Label(body, text="—", bg=pal["card"], fg=pal["text"],
                                    font=fonts.h3, anchor="w", justify="left",
                                    wraplength=1100)
        self.clean_title.pack(anchor="w")
        self.clean_sub = tk.Label(body, text="—", bg=pal["card"], fg=pal["text3"],
                                  font=fonts.small, anchor="w", justify="left",
                                  wraplength=1100)
        self.clean_sub.pack(anchor="w", pady=(4, 12))
        self.stats_row = tk.Frame(body, bg=pal["card"])
        self.stats_row.pack(fill="x")

        # 一键清除
        card = Card(wrap, pal, fonts, "一键清除", "01")
        card.pack(fill="x", pady=(0, 14))
        body = card.body
        note(body, "移除 addons/metamod、addons/counterstrikesharp、overrides、backup 和工作台写入的 cfg，"
                   "并把 gameinfo.gi 还原成官方版本。建议先退出 CS2。", pal, fonts, pady=(0, 10))
        acts = tk.Frame(body, bg=pal["card"])
        acts.pack(fill="x")
        _button(acts, "一键删除全部模组文件", pal, fonts, self.uninstall, "danger",
                fonts.small, padx=14, pady=5).pack(side="left", padx=(0, 8))
        _button(acts, "校验是否干净", pal, fonts, self.verify, "subtle", fonts.small,
                padx=14, pady=5).pack(side="left")
        self.result_label = tk.Label(body, text="", bg=pal["card"], fg=pal["text2"],
                                     font=fonts.small, anchor="w", justify="left",
                                     wraplength=1100)
        self.result_label.pack(fill="x", pady=(10, 0))
        acts2 = tk.Frame(body, bg=pal["card"])
        acts2.pack(fill="x", pady=(10, 0))
        _button(acts2, "修复官匹（写回官方文件）", pal, fonts, self.repair_online,
                "subtle", fonts.small, padx=12, pady=4).pack(side="left", padx=(0, 8))
        _button(acts2, "Steam 校验 CS2 文件", pal, fonts, self.steam_validate,
                "subtle", fonts.small, padx=12, pady=4).pack(side="left")
        note(body, "官匹（VAC）会校验 gameinfo.gi 的哈希：删完模组如果仍提示「游戏文件无签名」，"
                   "点「Steam 校验 CS2 文件」重下一份官方原件即可。", pal, fonts, pady=(8, 0))

        # 重新导入
        card = Card(wrap, pal, fonts, "重新导入", "02")
        card.pack(fill="x", pady=(0, 14))
        body = card.body
        note(body, "想再练人机时点这里，按台账重新写入全部模组文件并切回「离线全功能」。",
             pal, fonts, pady=(0, 10))
        acts = tk.Frame(body, bg=pal["card"])
        acts.pack(fill="x")
        _button(acts, "重新导入模组", pal, fonts, self.reinstall, "normal", fonts.small,
                padx=14, pady=5).pack(side="left", padx=(0, 8))
        _button(acts, "打开 game/csgo", pal, fonts, lambda: self.app.act(
            "/api/open", {"target": "csgo"}), "subtle", fonts.small,
            padx=14, pady=5).pack(side="left")

        # 台账
        card = Card(wrap, pal, fonts, "台账清单", "")
        card.pack(fill="x")
        self.ledger_count = tk.Label(card.body, text="—", bg=pal["card"], fg=pal["text3"],
                                     font=fonts.tiny, anchor="w")
        self.ledger_count.pack(anchor="w")
        self.ledger_list = tk.Frame(card.body, bg=pal["card"])
        self.ledger_list.pack(fill="x", pady=(8, 0))

        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self):
        pal, fonts = self.app.pal, self.app.fonts
        h = self.app.health
        ledger = h.get("ledger") or {"count": 0, "sizeMb": 0, "groups": []}
        clean = h.get("clean") or {"clean": True, "issues": []}
        modded = (ledger.get("owned") or 0) > 0 or h.get("gameinfo") not in ("online", None)

        title = ("当前是官方原版状态，可以安全进在线匹配" if clean.get("clean") else
                 ("当前装有模组，先清理再打官方匹配" if modded else "检测到残留文件，建议清理"))
        self.clean_title.configure(text=title,
                                   fg=pal["ok"] if clean.get("clean") else pal["text"])
        issues = clean.get("issues") or []
        self.clean_sub.configure(text=(
            "gameinfo.gi 未被修改，addons / overrides 均不存在" if clean.get("clean") else
            (" · ".join(issues[:3]) + (f" · 等 {len(issues)} 项" if len(issues) > 3 else "")
             if issues else "—")))

        for child in self.stats_row.winfo_children():
            child.destroy()
        stats = [
            ("台账文件", ledger.get("count", 0), "个"),
            ("占用空间", ledger.get("sizeMb", 0), "MB"),
            ("被改写", ledger.get("modifiedCount", 0), "个"),
            ("部署时间", (ledger.get("installedAt") or "—")[5:], ""),
        ]
        for idx, (key, value, unit) in enumerate(stats):
            self.stats_row.columnconfigure(idx, weight=1, uniform="cs")
            box = tk.Frame(self.stats_row, bg=pal["card2"])
            box.grid(row=0, column=idx, sticky="nsew", padx=(0, 8) if idx < 3 else 0)
            tk.Label(box, text=key, bg=pal["card2"], fg=pal["text3"],
                     font=fonts.tiny).pack(anchor="w", padx=12, pady=(8, 0))
            row = tk.Frame(box, bg=pal["card2"])
            row.pack(anchor="w", padx=12, pady=(0, 8))
            tk.Label(row, text=str(value), bg=pal["card2"], fg=pal["text"],
                     font=fonts.h3).pack(side="left")
            if unit:
                tk.Label(row, text=unit, bg=pal["card2"], fg=pal["text3"],
                         font=fonts.tiny).pack(side="left", padx=(4, 0))

        self.ledger_count.configure(text=f"{ledger.get('count', 0)} 个文件 / "
                                        f"{ledger.get('sizeMb', 0)} MB")
        for child in self.ledger_list.winfo_children():
            child.destroy()
        groups = ledger.get("groups") or []
        modified = ledger.get("modified") or []
        for idx, group in enumerate(groups):
            row = tk.Frame(self.ledger_list, bg=pal["card2"] if idx % 2 else pal["card"])
            row.pack(fill="x", pady=1)
            tk.Label(row, text="−", bg=row["bg"], fg=pal["text3"], font=fonts.bold,
                     width=2).pack(side="left", padx=(8, 0))
            tk.Label(row, text=group.get("path", ""), bg=row["bg"], fg=pal["text2"],
                     font=fonts.mono_sm, anchor="w").pack(side="left")
            tk.Label(row, text=f"{group.get('files', 0)} 个 · {group.get('sizeMb', 0)} MB",
                     bg=row["bg"], fg=pal["text3"], font=fonts.tiny).pack(
                         side="right", padx=10)
        for rel in modified:
            row = tk.Frame(self.ledger_list, bg=pal["card2"])
            row.pack(fill="x", pady=1)
            tk.Label(row, text="↺", bg=row["bg"], fg=pal["text3"], font=fonts.bold,
                     width=2).pack(side="left", padx=(8, 0))
            tk.Label(row, text=rel, bg=row["bg"], fg=pal["text2"], font=fonts.mono_sm,
                     anchor="w").pack(side="left")
            tk.Label(row, text="将还原", bg=row["bg"], fg=pal["text3"],
                     font=fonts.tiny).pack(side="right", padx=10)
        if not groups and not modified:
            tk.Label(self.ledger_list, text="台账为空，说明最近没有部署记录",
                     bg=pal["card"], fg=pal["text3"], font=fonts.small).pack(pady=6)

    # ------------------------------------------------------------------
    def uninstall(self):
        if not messagebox.askyesno(
                "确认删除",
                "会移除所有模组文件、工作台写入的 cfg，并把 gameinfo.gi 还原成官方原件。\n\n"
                "游戏本体文件（maps / bin / pak01_*.vpk）不会动。建议先退出 CS2。\n\n继续吗？",
                parent=self.app.root, icon="warning", default="no"):
            return

        def done(result):
            result = result or {}
            exact = result.get("gameinfoExact")
            lines = [
                f"已删除 {result.get('removed', 0)} 个文件 / {result.get('sizeMb', 0)} MB",
                f"gameinfo.gi：{'与官方原件逐字节一致' if exact else '已写回官方原件（待比对）'}",
            ]
            if result.get("needsSteamVerify"):
                lines.append("没能比对到官方原件 → 建议点「Steam 校验 CS2 文件」")
            self.result_label.configure(text=" · ".join(lines),
                                        fg=self.app.pal["ok"] if exact else self.app.pal["warn"])
            self.app.toast("已删除全部模组文件，可以进官匹了")

        self.app.act("/api/uninstall", {}, on_done=done, label="正在删除模组…")

    def verify(self):
        def done(result):
            result = result or {}
            if result.get("clean"):
                self.result_label.configure(text="干净：可以直接进在线匹配", fg=self.app.pal["ok"])
                self.app.toast("环境干净，可以进官匹")
            else:
                issues = result.get("issues") or []
                self.result_label.configure(text="仍有残留：" + "；".join(issues),
                                             fg=self.app.pal["bad"])
                self.app.toast("仍有残留，看下面的清单", True)

        self.app.act("/api/verify", {}, on_done=done, label="正在校验…")

    def repair_online(self):
        def done(result):
            result = result or {}
            ok = result.get("gameinfoExact")
            self.result_label.configure(
                text="gameinfo.gi 已写回官方原件" + ("（逐字节一致）" if ok else "（未能比对 build）"),
                fg=self.app.pal["ok"] if ok else self.app.pal["warn"])
            self.app.toast("已修复官匹文件", not ok)

        self.app.act("/api/online/repair", {}, on_done=done, label="正在修复官匹文件…")

    def steam_validate(self):
        self.app.act("/api/steam/validate", {},
                     ok="已让 Steam 校验 CS2 文件，等右下角跑完即可", label="正在唤起 Steam…")

    def reinstall(self):
        def reinstalled(_result):
            self.app.act("/api/mode", {"mode": "offline"}, ok="模组已重新导入，并切回离线全功能")

        self.app.act("/api/install", {}, on_done=reinstalled, label="正在重新导入…")
