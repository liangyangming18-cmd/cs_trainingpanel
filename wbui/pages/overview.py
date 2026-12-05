# -*- coding: utf-8 -*-
"""概览页：启动游戏、环境状态、运行模式、就绪检查。"""

from __future__ import annotations

import tkinter as tk

from ..widgets import ScrollArea, _button, autowrap, section


class OverviewPage:
    def __init__(self, app, parent):
        self.app = app
        pal, fonts = app.pal, app.fonts
        self.frame = ScrollArea(parent, pal)
        self.scroll = self.frame
        root = self.frame.inner
        wrap = tk.Frame(root, bg=pal["bg"])
        wrap.pack(fill="both", expand=True, padx=28, pady=(22, 28))

        # ---- 启动卡片 ----
        self.hero = tk.Frame(wrap, bg=pal["card"], highlightbackground=pal["stroke"],
                             highlightthickness=1)
        self.hero.pack(fill="x")
        info = tk.Frame(self.hero, bg=pal["card"])
        info.pack(side="left", fill="both", expand=True, padx=24, pady=20)
        tk.Label(info, text="COUNTER-STRIKE 2", bg=pal["card"], fg=pal["text3"],
                 font=fonts.tiny).pack(anchor="w")
        self.ph_title = tk.Label(info, text="离线人机对局", bg=pal["card"], fg=pal["text"],
                                 font=fonts.hero, anchor="w")
        self.ph_title.pack(anchor="w", pady=(6, 4))
        self.ph_meta = tk.Label(info, text="—", bg=pal["card"], fg=pal["text3"],
                                font=fonts.mono, anchor="w")
        self.ph_meta.pack(anchor="w")
        state = tk.Frame(info, bg=pal["card"])
        state.pack(anchor="w", pady=(12, 0))
        self.ph_dot = tk.Canvas(state, width=9, height=9, bg=pal["card"],
                                highlightthickness=0, bd=0)
        self.ph_dot.pack(side="left")
        self.ph_state = tk.Label(state, text="检查环境…", bg=pal["card"], fg=pal["text2"],
                                 font=fonts.small)
        self.ph_state.pack(side="left", padx=(8, 0))

        self.launch_btn = _button(self.hero, "▶  启动游戏", pal, fonts, self.launch,
                                  "accent", fonts.h2, padx=34, pady=20)
        self.launch_btn.pack(side="right", padx=24, pady=20)

        # ---- 训练环境 ----
        section(wrap, pal, fonts, "训练环境",
                "本地人机对打 · 服务器端换肤 · 全部在 -insecure 离线环境下运行", gap=22)
        self.status_grid = tk.Frame(wrap, bg=pal["bg"])
        self.status_grid.pack(fill="x")

        # ---- 运行模式 ----
        section(wrap, pal, fonts, "运行模式",
                "选一个即可，切换会立刻改写 game/csgo/gameinfo.gi 的挂载项", gap=22)
        self.mode_grid = tk.Frame(wrap, bg=pal["bg"])
        self.mode_grid.pack(fill="x")

        # ---- 就绪检查 ----
        section(wrap, pal, fonts, "就绪检查", "全部通过后即可直接开打", gap=22)
        self.check_card = tk.Frame(wrap, bg=pal["card"], highlightbackground=pal["stroke"],
                                   highlightthickness=1)
        self.check_card.pack(fill="x")
        self.checklist = tk.Frame(self.check_card, bg=pal["card"])
        self.checklist.pack(fill="x", padx=6, pady=6)

        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self):
        pal, fonts = self.app.pal, self.app.fonts
        h, S = self.app.health, self.app.S
        m = S.get("match") or {}
        modes = self.app.meta.get("modes") or {}
        gamemodes = self.app.meta.get("gamemodes") or {}
        diff = self.app.meta.get("difficulty") or {}

        mounted = h.get("gameinfo") in ("offline", "skin", "boost")
        online = S.get("mode") == "online"
        ready = h.get("found") and (online or (h.get("metamod") and h.get("cssharp")))

        self.ph_title.configure(text="在线原版（不加载模组）" if online else
                                (modes.get(S.get("mode")) or {}).get("label") or S.get("mode"))
        self.ph_meta.configure(text=(
            f"{m.get('map','—')} · {(gamemodes.get(m.get('gamemode')) or {}).get('label') or m.get('gamemode','—')}"
            f" · {diff.get(S.get('difficulty')) or S.get('difficulty','—')} 难度"
            f" · {m.get('botQuota','—')} 个机器人"))

        self.ph_dot.delete("all")
        if online:
            state, color = "在线原版模式不加载模组，想练人机先在下面切模式", pal["warn"]
        elif not h.get("found"):
            state, color = "没找到 CS2 目录，先去「部署」页指定", pal["bad"]
        elif not mounted:
            state, color = "模组没挂载，点「部署」页一键自检并修复", pal["bad"]
        elif ready:
            state = "环境就绪 · 免插件强化，-insecure 开打" if S.get("mode") == "boost" \
                else "环境就绪 · 强化 AI + 换肤，-insecure 开打"
            color = pal["ok"]
        else:
            state, color = "插件未就绪，建议先到「部署」页修复，或切到免插件强化", pal["warn"]
        self.ph_state.configure(text=state, fg=color)
        self.ph_dot.create_oval(1, 1, 8, 8, fill=color, outline="")
        self.launch_btn.configure(state="disabled" if (online or not h.get("found")) else "normal")

        # 状态卡片
        for child in self.status_grid.winfo_children():
            child.destroy()
        cards = [
            ("CS2 安装目录", "已定位" if h.get("found") else "未找到",
             self.app.paths.get("cs2Root") or "请到「部署」页指定",
             "ok" if h.get("found") else "bad"),
            ("Metamod:Source", "已安装" if h.get("metamod") else "缺失",
             "addons/metamod" if h.get("metamod") else "未找到 addons/metamod",
             "ok" if h.get("metamod") else "bad"),
            ("CounterStrikeSharp", f"v{h.get('cssharpVersion')}" if h.get("cssharp") else "缺失",
             f"{len(h.get('plugins') or [])} 个插件" if h.get("cssharp") else "core 未就绪",
             "ok" if h.get("cssharp") else "bad"),
            ("换肤插件", "InventorySimulator" if h.get("invsim") else "未安装",
             self._skin_source_text(h, S),
             "ok" if h.get("invsim") and (S.get("skinSource") == "site" or h.get("inventories"))
             else ("warn" if h.get("invsim") else "bad")),
            ("当前挂载", self._mount_label(h),
             self._mount_desc(h), "warn" if h.get("gameinfo") in ("online", "suspended") else "ok"),
        ]
        for col, (label, value, sub, st) in enumerate(cards):
            self.status_grid.columnconfigure(col, weight=1, uniform="stat")
            card = tk.Frame(self.status_grid, bg=pal["card"],
                            highlightbackground=pal["stroke"], highlightthickness=1)
            card.grid(row=0, column=col, sticky="nsew", padx=(0, 8) if col < len(cards) - 1 else 0)
            top = tk.Frame(card, bg=pal["card"])
            top.pack(fill="x", padx=14, pady=(12, 0))
            tk.Label(top, text=label, bg=pal["card"], fg=pal["text3"],
                     font=fonts.small).pack(side="left")
            flag = {"ok": "OK", "warn": "CHECK", "bad": "MISS"}[st]
            fg = {"ok": pal["ok"], "warn": pal["warn"], "bad": pal["bad"]}[st]
            tk.Label(top, text=flag, bg=pal["card"], fg=fg, font=fonts.tiny).pack(side="right")
            value_lbl = tk.Label(card, text=value, bg=pal["card"], fg=pal["text"],
                                 font=fonts.bold, anchor="w", justify="left")
            value_lbl.pack(fill="x", padx=14, pady=(8, 2))
            sub_lbl = tk.Label(card, text=sub, bg=pal["card"], fg=pal["text3"],
                               font=fonts.tiny, anchor="w", justify="left")
            sub_lbl.pack(fill="x", padx=14, pady=(0, 12))
            autowrap(value_lbl, card, 26)
            autowrap(sub_lbl, card, 26)

        # 模式卡片
        for child in self.mode_grid.winfo_children():
            child.destroy()
        for idx, (key, meta) in enumerate(modes.items()):
            self.mode_grid.columnconfigure(idx, weight=1, uniform="mode")
            active = S.get("mode") == key
            card = tk.Frame(self.mode_grid, bg=pal["card"],
                            highlightbackground=pal["accent"] if active else pal["stroke"],
                            highlightthickness=1)
            card.grid(row=0, column=idx, sticky="nsew",
                      padx=(0, 8) if idx < len(modes) - 1 else 0)
            inner = tk.Frame(card, bg=pal["card"])
            inner.pack(fill="both", expand=True, padx=16, pady=14)
            tk.Label(inner, text=f"MODE 0{idx + 1}", bg=pal["card"],
                     fg=pal["accent"] if active else pal["text3"],
                     font=fonts.tiny).pack(anchor="w")
            tk.Label(inner, text=meta.get("label", key), bg=pal["card"], fg=pal["text"],
                     font=fonts.h3).pack(anchor="w", pady=(6, 4))
            desc = tk.Label(inner, text=meta.get("desc", ""), bg=pal["card"],
                            fg=pal["text3"], font=fonts.small, justify="left", anchor="w")
            desc.pack(fill="x", anchor="w")
            autowrap(desc, inner, 4, 120)
            for widget in (card, inner, *inner.winfo_children()):
                widget.bind("<Button-1>", lambda _e, k=key: self.pick_mode(k))
                try:
                    widget.configure(cursor="hand2")
                except tk.TclError:
                    pass

        # 就绪检查
        for child in self.checklist.winfo_children():
            child.destroy()
        mounted_ok = mounted and h.get("gameinfoOrderOk") is not False
        checks = [
            ("CS2 目录已定位", h.get("found"), self.app.paths.get("cs2Root") or "—"),
            ("Metamod 已安装", h.get("metamod") and h.get("metamodOk") is not False,
             f"{h.get('metamodVersion') or 'addons/metamod'}"
             + ("（需 2.0.0.1494+）" if h.get("metamodOk") is False else "")),
            ("CounterStrikeSharp 适配版", bool(h.get("cssharpAdapted")),
             f"已装 {h.get('cssharpVersion') or '?'}（需 1.0.381+）" if h.get("cssharpVersion")
             else "未安装"),
            ("gameinfo 已挂载", mounted_ok,
             "挂载写在 Game csgo 之后 → Metamod 不会加载" if mounted_ok is False else
             ("免插件模式：只挂 overrides" if h.get("gameinfo") == "boost"
              else "csgo/gameinfo.gi（在 Game csgo 之前）")),
            ("强化 AI 插件在位", len([p for p in (h.get("plugins") or [])
                                      if p != "InventorySimulator"]) >= 8,
             f"{len(h.get('plugins') or [])} 个插件"),
            ("InventorySimulator 已安装", h.get("invsim"),
             f"v{h.get('invsimVersion')}" + ("" if h.get("invsimSynced") else "（待更新）")
             if h.get("invsimVersion") else "plugins/InventorySimulator"),
            ("官网库存已同步" if S.get("skinSource") == "site" else "本地库存已保存",
             bool((S.get("siteCache") or {}).get("at")) if S.get("skinSource") == "site"
             else h.get("inventories"),
             "inventory.cstrike.app" if S.get("skinSource") == "site" else "本地库存"),
            ("插件真人身份（BotHider）", h.get("botHider") and
             server_ver_ok(h.get("botHiderVersion")),
             h.get("botHiderVersion") or "未安装（bot 名字会退回机器人 1/2/3）"),
            ("上次进图插件真的加载了", bool((h.get("runtime") or {}).get("loaded"))
             and bool((h.get("runtime") or {}).get("invsim")),
             (f"{(h.get('runtime') or {}).get('at', '')[5:16]} · "
              f"{(h.get('runtime') or {}).get('loaded')} 个插件，含换肤"
              if (h.get("runtime") or {}).get("loaded") else "还没进过游戏（先进一局再看）")),
            ("对局配置已写入", h.get("cfg"), "cfg/wb_match.cfg"),
            ("难度覆盖已就位", bool(h.get("difficultyVpk")),
             f"overrides/botprofile.vpk ({h.get('difficultyVpk')})"
             if h.get("difficultyVpk") else "未应用"),
        ]
        for idx, (text, ok, hint) in enumerate(checks):
            row = tk.Frame(self.checklist, bg=pal["card"])
            row.pack(fill="x", padx=10, pady=4)
            tk.Label(row, text="✓" if ok else "·", bg=pal["card"],
                     fg=pal["ok"] if ok else pal["bad"], font=fonts.bold,
                     width=2).pack(side="left")
            tk.Label(row, text=text, bg=pal["card"], fg=pal["text2"] if ok else pal["text"],
                     font=fonts.body, anchor="w", width=28).pack(side="left")
            tk.Label(row, text=hint, bg=pal["card"], fg=pal["text3"], font=fonts.tiny,
                     anchor="w").pack(side="left", padx=(10, 0))

    # ------------------------------------------------------------------
    def _skin_source_text(self, h, S):
        if S.get("skinSource") == "site":
            at = (S.get("siteCache") or {}).get("at")
            return "皮肤源 inventory.cstrike.app" + (f" · {at} 同步" if at else "")
        return "皮肤源 本地库存" + (f" · {S.get('lastServedAt')} 已下发"
                                 if S.get("lastServedAt") else "")

    def _mount_label(self, h):
        return {"offline": "离线全功能", "boost": "强化人机（免插件）", "skin": "仅换肤",
                "suspended": "模组已挂起"}.get(h.get("gameinfo"), "在线原版")

    def _mount_desc(self, h):
        return {"offline": "metamod + botprofile 覆盖",
                "boost": "仅 botprofile 覆盖，不加载插件",
                "skin": "仅挂载 metamod，机器人插件停用",
                "suspended": "已摘掉 metamod 挂载，按原版启动"}.get(
                    h.get("gameinfo"), "官方匹配，无模组")

    def pick_mode(self, key):
        if key == self.app.S.get("mode"):
            return
        label = (self.app.meta.get("modes") or {}).get(key, {}).get("label", key)
        self.app.act("/api/mode", {"mode": key}, ok=f"已切换：{label}")

    def launch(self):
        page = self.app.pages.get("match")
        payload = {"match": page.collect() if page else {}, "useSteam": True}
        self.launch_btn.configure(state="disabled")
        self.app.act("/api/launch", payload, on_done=self._launched,
                     label="正在启动…")

    def _launched(self, result):
        result = result or {}
        if result.get("autoBoost"):
            self.app.toast("完整模组与当前 CS2 不兼容，已自动切到「强化人机（免插件）」并启动", True)
        else:
            self.app.toast("已发送启动命令，正在看护启动过程…")


def server_ver_ok(version) -> bool:
    """BotHider 是否达到 0.7.2（低于它进图必崩）。"""
    import re

    if not version:
        return False
    nums = [int(x) for x in re.findall(r"\d+", str(version))] or [0]
    return nums >= [0, 7, 2]
