# -*- coding: utf-8 -*-
"""对局页：模式地图、机器人、回合规则、插件 cfg 同步、启动参数。"""

from __future__ import annotations

import tkinter as tk

from ..widgets import (Card, ChipRow, ScrollArea, Slider, Switch, _button,
                       autowrap, entry, note, section)


class MatchPage:
    def __init__(self, app, parent):
        self.app = app
        pal, fonts = app.pal, app.fonts
        self.frame = ScrollArea(parent, pal)
        self.scroll = self.frame
        root = self.frame.inner
        wrap = tk.Frame(root, bg=pal["bg"])
        wrap.pack(fill="both", expand=True, padx=28, pady=(22, 28))

        # 标题行
        head = tk.Frame(wrap, bg=pal["bg"])
        head.pack(fill="x")
        left = tk.Frame(head, bg=pal["bg"])
        left.pack(side="left")
        tk.Label(left, text="人机对局", bg=pal["bg"], fg=pal["text"], font=fonts.h1).pack(anchor="w")
        tk.Label(left, text="模式、难度、预设、机器人买什么、回合规则，改完自动保存；"
                            "回「概览」点「启动游戏」即生效",
                 bg=pal["bg"], fg=pal["text3"], font=fonts.small).pack(anchor="w", pady=(4, 0))
        right = tk.Frame(head, bg=pal["bg"])
        right.pack(side="right")
        self.bot_dir_label = tk.Label(right, text="—", bg=pal["bg"], fg=pal["text3"],
                                      font=fonts.tiny)
        self.bot_dir_label.pack(anchor="e", pady=(0, 6))
        _button(right, "打开 CS2BotImprover", pal, fonts, self.open_bot_dir, "subtle",
                fonts.small, padx=12, pady=5).pack(anchor="e")

        # 兼容性
        self.compat = tk.Frame(wrap, bg=pal["card"], highlightbackground=pal["stroke"],
                               highlightthickness=1)
        self.compat.pack(fill="x", pady=(18, 14))
        cbody = tk.Frame(self.compat, bg=pal["card"])
        cbody.pack(fill="x", padx=16, pady=14)
        chead = tk.Frame(cbody, bg=pal["card"])
        chead.pack(fill="x")
        tk.Label(chead, text="运行时与兼容性", bg=pal["card"], fg=pal["text"],
                 font=fonts.h3).pack(side="left")
        self.compat_tag = tk.Label(chead, text="检测中", bg=pal["card2"], fg=pal["text3"],
                                   font=fonts.tiny, padx=8, pady=2)
        self.compat_tag.pack(side="right")
        line = tk.Frame(cbody, bg=pal["card"])
        line.pack(fill="x", pady=(10, 2))
        self.compat_dot = tk.Canvas(line, width=9, height=9, bg=pal["card"],
                                    highlightthickness=0, bd=0)
        self.compat_dot.pack(side="left")
        self.compat_title = tk.Label(line, text="正在读取游戏版本…", bg=pal["card"],
                                     fg=pal["text"], font=fonts.bold, anchor="w",
                                     justify="left")
        self.compat_title.pack(side="left", padx=(8, 0), fill="x", expand=True)
        autowrap(self.compat_title, line, 30)
        self.compat_detail = tk.Label(cbody, text="—", bg=pal["card"], fg=pal["text3"],
                                      font=fonts.small, anchor="w", justify="left")
        self.compat_detail.pack(fill="x", pady=(4, 10))
        autowrap(self.compat_detail, cbody, 4)
        acts = tk.Frame(cbody, bg=pal["card"])
        acts.pack(fill="x")
        self.compat_fix = _button(acts, "更新换肤与插件", pal, fonts,
                                  self.repair_plugins, "accent", fonts.small, padx=12, pady=5)
        self.compat_fix.pack(side="left", padx=(0, 8))
        self.compat_reload = _button(acts, "恢复完整模组", pal, fonts, self.resume_mods,
                                     "normal", fonts.small, padx=12, pady=5)
        self.compat_reload.pack(side="left", padx=(0, 8))
        self.compat_boost = _button(acts, "免插件强化", pal, fonts, self.boost_mode,
                                    "normal", fonts.small, padx=12, pady=5)
        self.compat_boost.pack(side="left", padx=(0, 8))
        self.compat_check = _button(acts, "检查模组更新", pal, fonts, self.check_mod,
                                    "subtle", fonts.small, padx=12, pady=5)
        self.compat_check.pack(side="left", padx=(0, 8))
        self.compat_safe = _button(acts, "原版启动", pal, fonts, self.safe_launch,
                                   "subtle", fonts.small, padx=12, pady=5)
        self.compat_safe.pack(side="left")
        self.compat_ver = tk.Label(cbody, text="—", bg=pal["card"], fg=pal["text3"],
                                   font=fonts.tiny, anchor="w", justify="left")
        self.compat_ver.pack(fill="x", pady=(10, 0))
        autowrap(self.compat_ver, cbody, 4)

        # ---- A 模式与地图 ----
        card = Card(wrap, pal, fonts, "模式与地图", "A")
        card.pack(fill="x", pady=(0, 14))
        body = card.body
        tk.Label(body, text="游戏模式", bg=pal["card"], fg=pal["text2"],
                 font=fonts.small).pack(anchor="w")
        self.gm_row = ChipRow(body, pal, fonts, [(k, v.get("label", k))
                                                 for k, v in (app.meta.get("gamemodes") or {}).items()],
                              on_pick=lambda k: self._set_match("gamemode", k), per_row=8)
        self.gm_row.pack(fill="x", pady=(6, 12))
        tk.Label(body, text="地图    启动时直接进这张图", bg=pal["card"], fg=pal["text2"],
                 font=fonts.small).pack(anchor="w")
        self.map_grid = tk.Frame(body, bg=pal["card"])
        self.map_grid.pack(fill="x", pady=(6, 0))
        self.map_cells: dict[str, tk.Frame] = {}
        for idx, (mid, cn) in enumerate(app.meta.get("maps") or []):
            cell = tk.Frame(self.map_grid, bg=pal["ctl"], highlightthickness=1,
                            highlightbackground=pal["stroke"])
            cell.grid(row=idx // 4, column=idx % 4, sticky="nsew", padx=(0, 6), pady=(0, 6))
            self.map_grid.columnconfigure(idx % 4, weight=1, uniform="map")
            inner = tk.Frame(cell, bg=pal["ctl"])
            inner.pack(fill="both", expand=True, padx=10, pady=8)
            name = tk.Label(inner, text=mid.replace("de_", "").replace("cs_", ""),
                            bg=pal["ctl"], fg=pal["text"], font=fonts.bold, anchor="w")
            name.pack(anchor="w")
            cnl = tk.Label(inner, text=cn, bg=pal["ctl"], fg=pal["text3"],
                           font=fonts.tiny, anchor="w")
            cnl.pack(anchor="w")
            for widget in (cell, inner, name, cnl):
                widget.bind("<Button-1>", lambda _e, m=mid: self._set_match("map", m))
            self.map_cells[mid] = (cell, inner, name, cnl)

        # ---- B 机器人 ----
        card = Card(wrap, pal, fonts, "机器人", "B")
        card.pack(fill="x", pady=(0, 14))
        body = card.body
        tk.Label(body, text="难度档位    决定 overrides/botprofile.vpk，免插件模式同样生效",
                 bg=pal["card"], fg=pal["text2"], font=fonts.small).pack(anchor="w")
        self.diff_row = ChipRow(body, pal, fonts,
                                [(k, v) for k, v in (app.meta.get("difficulty") or {}).items()],
                                on_pick=self.pick_difficulty, per_row=6)
        self.diff_row.pack(fill="x", pady=(6, 4))
        self.diff_note = tk.Label(body, text="", bg=pal["card"], fg=pal["text3"],
                                  font=fonts.small, anchor="w")
        self.diff_note.pack(fill="x", pady=(0, 10))

        grid = tk.Frame(body, bg=pal["card"])
        grid.pack(fill="x", pady=(0, 10))
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)
        aim_box = tk.Frame(grid, bg=pal["card"])
        aim_box.grid(row=0, column=0, sticky="ew", padx=(0, 18))
        tk.Label(aim_box, text="瞄准习惯    插件模式有效", bg=pal["card"], fg=pal["text2"],
                 font=fonts.small).pack(anchor="w")
        self.aim_row = ChipRow(aim_box, pal, fonts,
                               [("head", "锁头"), ("mixed", "混合"), ("body", "锁身")],
                               on_pick=self.pick_aim, per_row=3)
        self.aim_row.pack(fill="x", pady=(6, 0))
        nade_box = tk.Frame(grid, bg=pal["card"])
        nade_box.grid(row=0, column=1, sticky="ew")
        tk.Label(nade_box, text="投掷物    插件模式有效", bg=pal["card"], fg=pal["text2"],
                 font=fonts.small).pack(anchor="w")
        self.nade_row = ChipRow(nade_box, pal, fonts,
                                [("off", "禁用"), ("less", "少量"), ("normal", "正常"),
                                 ("more", "更多"), ("max", "狂丢")],
                                on_pick=self.pick_nades, per_row=5)
        self.nade_row.pack(fill="x", pady=(6, 0))

        self.sl_quota = self._slider(body, "机器人数量", "botQuota", 0, 10, 1, lambda v: f"{int(v)}")

        # ---- C 回合规则 ----
        card = Card(wrap, pal, fonts, "回合规则", "C")
        card.pack(fill="x", pady=(0, 14))
        body = card.body
        g2 = tk.Frame(body, bg=pal["card"])
        g2.pack(fill="x")
        g2.columnconfigure(0, weight=1)
        g2.columnconfigure(1, weight=1)
        box1 = tk.Frame(g2, bg=pal["card"])
        box1.grid(row=0, column=0, sticky="ew", padx=(0, 18))
        box2 = tk.Frame(g2, bg=pal["card"])
        box2.grid(row=0, column=1, sticky="ew")
        self.sl_round = self._slider(box1, "回合时长（分钟）", "roundTime", 0.5, 3, 0.01,
                                     lambda v: f"{v:.2f}")
        self.sl_freeze = self._slider(box2, "冻结时间（秒）", "freezeTime", 0, 15, 1,
                                      lambda v: f"{int(v)}")
        self.sl_money = self._slider(box1, "起始金钱", "startMoney", 0, 16000, 50,
                                     lambda v: f"{int(v)}")
        self.sl_c4 = self._slider(box2, "C4 计时（秒）", "c4timer", 30, 60, 5,
                                  lambda v: f"{int(v)}")

        rows = tk.Frame(body, bg=pal["card"])
        rows.pack(fill="x", pady=(8, 0))
        self.sw_ff = self._switch_row(rows, "友军伤害", "mp_friendlyfire", "friendlyFire")
        self.sw_automap = self._switch_row(rows, "启动时直接进图", "带上 +map 参数，跳过主菜单", "autoMap")
        self.sw_apply = self._switch_row(rows, "启动时应用 AI 设置", "写入插件预设的 exec 行",
                                         "applyPluginCmds")

        # ---- D 插件同步 ----
        card = Card(wrap, pal, fonts, "强化人机插件同步", "D")
        card.pack(fill="x", pady=(0, 14))
        body = card.body
        tk.Label(body, text="机器人预设    对应插件里的 cfg/my_bot_*_config.cfg",
                 bg=pal["card"], fg=pal["text2"], font=fonts.small).pack(anchor="w")
        self.preset_row = ChipRow(body, pal, fonts,
                                  [(k, v.get("label", k)) for k, v in
                                   (app.meta.get("presets") or {}).items()],
                                  on_pick=self.pick_preset, per_row=6)
        self.preset_row.pack(fill="x", pady=(6, 4))
        self.preset_note = tk.Label(body, text="", bg=pal["card"], fg=pal["text3"],
                                    font=fonts.small, anchor="w")
        self.preset_note.pack(fill="x", pady=(0, 10))

        g2 = tk.Frame(body, bg=pal["card"])
        g2.pack(fill="x")
        g2.columnconfigure(0, weight=1)
        g2.columnconfigure(1, weight=1)
        lbox = tk.Frame(g2, bg=pal["card"])
        lbox.grid(row=0, column=0, sticky="ew", padx=(0, 18))
        tk.Label(lbox, text="机器人物品", bg=pal["card"], fg=pal["text2"],
                 font=fonts.small).pack(anchor="w")
        self.loadout_row = ChipRow(lbox, pal, fonts,
                                   [(k, v.get("label", k)) for k, v in
                                    (app.meta.get("loadouts") or {}).items()],
                                   on_pick=self.pick_loadout, per_row=3)
        self.loadout_row.pack(fill="x", pady=(6, 0))
        tk.Label(lbox, text="写 bot_loadout，机器人按这套装备买枪", bg=pal["card"],
                 fg=pal["text3"], font=fonts.tiny).pack(anchor="w")
        rbox = tk.Frame(g2, bg=pal["card"])
        rbox.grid(row=0, column=1, sticky="ew")
        self.sl_eco = self._slider(rbox, "ECO 上限", "ecoLimit", 0, 8000, 100,
                                   lambda v: f"{int(v)}")
        self.sw_botnades = self._switch_row(rbox, "允许机器人买雷", "", "botGrenades",
                                            inline=True)

        syncl = tk.Frame(body, bg=pal["card"])
        syncl.pack(fill="x", pady=(8, 2))
        self.sync_dot = tk.Canvas(syncl, width=9, height=9, bg=pal["card"],
                                  highlightthickness=0, bd=0)
        self.sync_dot.pack(side="left")
        self.sync_text = tk.Label(syncl, text="—", bg=pal["card"], fg=pal["text2"],
                                  font=fonts.small, anchor="w")
        self.sync_text.pack(side="left", padx=(8, 0))
        self.sync_path = tk.Label(body, text="—", bg=pal["card"], fg=pal["text3"],
                                  font=fonts.tiny, anchor="w", justify="left")
        self.sync_path.pack(fill="x", pady=(2, 10))
        autowrap(self.sync_path, body, 4)
        acts = tk.Frame(body, bg=pal["card"])
        acts.pack(fill="x")
        _button(acts, "写入插件配置", pal, fonts, self.push_botcfg, "accent",
                fonts.small, padx=12, pady=5).pack(side="left", padx=(0, 8))
        _button(acts, "从插件读取", pal, fonts, self.read_botcfg, "normal",
                fonts.small, padx=12, pady=5).pack(side="left", padx=(0, 8))
        _button(acts, "打开 cfg 目录", pal, fonts, self.open_bot_cfg, "subtle",
                fonts.small, padx=12, pady=5).pack(side="left")

        # ---- E 启动参数 ----
        card = Card(wrap, pal, fonts, "附加启动参数", "E")
        card.pack(fill="x", pady=(0, 14))
        body = card.body
        self.extra = entry(body, pal, fonts, mono=True)
        self.extra.pack(fill="x", ipady=5)
        note(body, "会追加到启动命令末尾，留空即可", pal, fonts)
        link = tk.Label(body, bg=pal["card"], fg=pal["text3"], font=fonts.tiny,
                        anchor="w", justify="left",
                        text=("好友联机：服务器按网络模式（sv_lan 0）启动，进图后控制台会打印 "
                              "[Server] SV:  ServerSteamID=[A:1:…] (数字)，"
                              "把这一整串原样发给好友，他输入 connect [A:1:…] (数字) 即可加入。"
                              "（写成 sv_lan 1 就变成纯局域网：不连 Steam、也没有这条地址）"))
        link.pack(fill="x", pady=(4, 0))
        autowrap(link, body, 4)
        acts = tk.Frame(body, bg=pal["card"])
        acts.pack(fill="x", pady=(10, 0))
        _button(acts, "写入 cfg 文件", pal, fonts, lambda: self.app.save_match(False),
                "normal", fonts.small, padx=12, pady=5).pack(side="left", padx=(0, 8))
        _button(acts, "查看生成的 cfg", pal, fonts, self.preview_cfg, "subtle",
                fonts.small, padx=12, pady=5).pack(side="left")

        self.refresh()

    # ------------------------------------------------------------------
    def _slider(self, parent, label, key, minimum, maximum, step, fmt):
        pal, fonts = self.app.pal, self.app.fonts
        box = tk.Frame(parent, bg=pal["card"])
        box.pack(fill="x", pady=(0, 8))
        top = tk.Frame(box, bg=pal["card"])
        top.pack(fill="x")
        tk.Label(top, text=label, bg=pal["card"], fg=pal["text2"],
                 font=fonts.small).pack(side="left")
        val = tk.Label(top, text="", bg=pal["card"], fg=pal["text3"], font=fonts.mono_sm)
        val.pack(side="right")
        slider = Slider(box, pal, minimum, maximum, 0, step,
                        on_change=lambda v, k=key, f=fmt, lbl=val: self._slider_changed(k, v, f, lbl))
        slider.pack(fill="x")
        return {"slider": slider, "value": val, "fmt": fmt, "key": key}

    def _slider_changed(self, key, value, fmt, label):
        label.configure(text=fmt(value))
        self.app.S.setdefault("match", {})[key] = value
        self.app.mark_dirty()

    def _switch_row(self, parent, title, desc, key, inline=False):
        pal, fonts = self.app.pal, self.app.fonts
        row = tk.Frame(parent, bg=pal["card"])
        row.pack(fill="x", pady=(4, 2))
        main = tk.Frame(row, bg=pal["card"])
        main.pack(side="left")
        tk.Label(main, text=title, bg=pal["card"], fg=pal["text2"],
                 font=fonts.small).pack(anchor="w")
        if desc:
            tk.Label(main, text=desc, bg=pal["card"], fg=pal["text3"],
                     font=fonts.tiny).pack(anchor="w")
        sw = Switch(row, pal, False, on_toggle=lambda v, k=key: self._toggle(k, v))
        sw.pack(side="right")
        return sw

    def _toggle(self, key, value):
        self.app.S.setdefault("match", {})[key] = bool(value)
        self.app.mark_dirty()

    # ------------------------------------------------------------------
    def refresh(self):
        pal, fonts = self.app.pal, self.app.fonts
        S, h, meta = self.app.S, self.app.health, self.app.meta
        m = S.setdefault("match", {})
        self.bot_dir_label.configure(text=meta.get("botDir") or "未找到 CS2BotImprover 目录")

        self.gm_row.set(m.get("gamemode"))
        self.diff_row.set(S.get("difficulty"))
        self.aim_row.set(S.get("aim"))
        self.nade_row.set(S.get("nades"))
        self.preset_row.set(m.get("preset"))
        self.loadout_row.set(m.get("loadout"))

        self.diff_note.configure(text={
            "Low": "botprofile.vpk = Low：反应慢、精度低，适合练枪与熟悉地图",
            "Medium": "botprofile.vpk = Medium：按 HLTV 数据混合，默认推荐",
            "High": "botprofile.vpk = High：极限反应与准度，压枪与预瞄训练",
        }.get(S.get("difficulty"), ""))
        presets = meta.get("presets") or {}
        self.preset_note.configure(text=(presets.get(m.get("preset")) or {}).get("desc", ""))

        for mid, (cell, inner, name, cnl) in self.map_cells.items():
            on = mid == m.get("map")
            bg = pal["accentSoft"] if on else pal["ctl"]
            for w in (cell, inner, name, cnl):
                w.configure(bg=bg)
            name.configure(fg=pal["accent"] if on else pal["text"])
            cell.configure(highlightbackground=pal["accent"] if on else pal["stroke"])

        for key, spec in (("botQuota", self.sl_quota), ("roundTime", self.sl_round),
                          ("freezeTime", self.sl_freeze), ("startMoney", self.sl_money),
                          ("c4timer", self.sl_c4), ("ecoLimit", self.sl_eco)):
            value = m.get(key, 0)
            spec["slider"].set(value)
            spec["value"].configure(text=spec["fmt"](float(value)))

        self.sw_ff.set(bool(m.get("friendlyFire")))
        self.sw_automap.set(bool(m.get("autoMap")))
        self.sw_apply.set(bool(m.get("applyPluginCmds")))
        self.sw_botnades.set(bool(m.get("botGrenades")))

        if self.app.root.focus_get() is not self.extra:
            self.extra.delete(0, "end")
            self.extra.insert(0, str(m.get("extraArgs") or ""))

        # 兼容性
        c = meta.get("compat") or {}
        stuck = c.get("status") in ("broken", "missing")
        boost_on = S.get("mode") == "boost"
        adapted = bool(h.get("cssharpAdapted"))
        css_ver = h.get("cssharpVersion") or ""
        tag = "免插件强化" if boost_on else (
            "不兼容" if stuck else (("已适配" if adapted else "待适配")))
        self.compat_tag.configure(text=tag, fg=pal["bad"] if stuck and not boost_on
                                  else (pal["ok"] if not stuck else pal["text2"]))
        if boost_on:
            title = "插件已适配当前 CS2，可以切回完整模组了" if adapted \
                else "当前用 botprofile 覆盖强化人机，游戏可以正常进"
            detail = (f"CounterStrikeSharp {css_ver} 已适配当前 CS2。点「恢复完整模组」把 "
                      "Metamod 插件挂回去，换肤和插件级强化会一起生效。"
                      if adapted else
                      "机器人手感、反应、行为树由 overrides/botprofile.vpk 提供，走引擎虚拟"
                      "文件系统，不需要任何插件。")
        elif stuck:
            title = c.get("title") or "—"
            detail = (c.get("detail") or "") + " 点「更新换肤与插件」装适配版，或先用「免插件强化」保底。"
        else:
            title = c.get("title") or "—"
            detail = c.get("detail") or ""
        self.compat_title.configure(text=title)
        self.compat_detail.configure(text=detail)
        self.compat_dot.delete("all")
        color = pal["bad"] if stuck and not boost_on else (pal["warn"] if not adapted else pal["ok"])
        self.compat_dot.create_oval(1, 1, 8, 8, fill=color, outline="")

        hider_old = not c.get("botHider") or (
            c.get("botHiderVersion") and c.get("minBotHider")
            and _ver_cmp(c.get("botHiderVersion"), c.get("minBotHider")) < 0)
        mounts = c.get("mounts") or {}
        need = (not adapted or hider_old or c.get("runtimeOk") is False
                or mounts.get("metamod") is False or mounts.get("orderOk") is False
                or c.get("metamodOk") is False
                or bool((c.get("invsim") or {}).get("pkgPresent")
                        and not (c.get("invsim") or {}).get("synced")))
        self.compat_fix.configure(state="normal" if need else "disabled",
                                  text="更新换肤与插件" if need else "插件已是适配版")
        self.compat_boost.configure(state="disabled" if boost_on else "normal",
                                    text="已是免插件强化" if boost_on else "免插件强化")
        self.compat_safe.configure(state="disabled" if boost_on else "normal")

        g = c.get("game") or {}
        parts = [
            f"游戏 {g.get('version') or '?'}" + (f"（{g.get('date')}）" if g.get("date") else ""),
            f"CSSharp 已装 {css_ver or '未知'}" + ("（适配）" if adapted else "（需 1.0.381+）"),
            f"Metamod {c.get('metamod') or '?'}" + (
                "（需 2.0.0.1494+）" if c.get("metamodOk") is False else ""),
            f"换肤 {(c.get('invsim') or {}).get('pkg') or '?'}" + (
                "（待更新）" if (c.get("invsim") or {}).get("pkgPresent")
                and not (c.get("invsim") or {}).get("synced") else ""),
            f"真人身份 {c.get('botHiderVersion') or '未装'}",
            "运行时：免插件强化" if boost_on else (
                "模组已挂起" if c.get("suspended") else
                ("Metamod 未挂载" if mounts.get("metamod") is False else "模组已挂载")),
            (("官匹：官方原件" if h.get("gameinfoExact") else
              ("官匹：待比对" if h.get("gameinfoClean") else "官匹：文件已改动"))
             if S.get("mode") == "online" else ""),
            f"工作台 v{meta.get('app') or '2.6.1'}",
        ]
        runtime = h.get("runtime") or {}
        if runtime.get("loaded"):
            parts.append(f"上次进图 {runtime.get('at', '')[5:16]} · {runtime.get('loaded')} 个插件"
                         + ("（含换肤 / 真人身份）" if runtime.get("invsim") and runtime.get("hider")
                            else "（缺换肤或真人身份）"))
        elif runtime.get("at"):
            parts.append(f"上次进图 {runtime.get('at')[5:16]} · 插件加载记录为空")
        self.compat_ver.configure(text=" · ".join([p for p in parts if p]))
        if runtime.get("error"):
            self.compat_detail.configure(text=(detail + "  上次运行报错：" + runtime["error"])[:400])

        info = meta.get("botcfg") or {}
        sync = meta.get("botSync") or {}
        ok_sync = bool(info.get("exists"))
        self.sync_dot.delete("all")
        self.sync_dot.create_oval(1, 1, 8, 8, fill=pal["ok"] if ok_sync else pal["text3"],
                                  outline="")
        if ok_sync:
            self.sync_text.configure(
                text=(f"与插件 cfg 已同步（{sync.get('at')} · "
                      f"{'CRLF' if sync.get('newline') == 'CRLF' else 'LF'}）")
                if sync.get("at") else
                f"当前生效：{(presets.get(m.get('preset')) or {}).get('label') or m.get('preset')}，"
                "点「写入插件配置」落盘")
        else:
            self.sync_text.configure(text="还没找到插件的预设 cfg，先点「安装 / 更新模组」")
        self.sync_path.configure(text=info.get("source") or "—")

    # ------------------------------------------------------------------
    def _set_match(self, key, value):
        if self.app.S.get("match", {}).get(key) == value:
            return
        self.app.S.setdefault("match", {})[key] = value
        self.refresh()
        self.app.mark_dirty()

    def collect(self) -> dict:
        m = dict(self.app.S.get("match") or {})
        m["extraArgs"] = self.extra.get().strip()
        return m

    def pick_difficulty(self, level):
        self.app.act("/api/difficulty", {"level": level}, ok="难度已切换，下次启动生效")

    def pick_aim(self, value):
        self.app.S["aim"] = value
        self.app.mark_dirty()

    def pick_nades(self, value):
        self.app.S["nades"] = value
        self.app.mark_dirty()

    def pick_preset(self, preset):
        self.app.act("/api/botcfg", {"action": "save", "preset": preset},
                     ok="已切换预设并写回插件 cfg")

    def pick_loadout(self, loadout):
        self.app.act("/api/botcfg", {"action": "save", "loadout": loadout},
                     ok="机器人装备已同步到 bot_loadout")

    def push_botcfg(self):
        m = self.app.S.get("match") or {}
        self.app.act("/api/botcfg", {
            "action": "save", "preset": m.get("preset"), "loadout": m.get("loadout"),
            "botGrenades": bool(m.get("botGrenades")), "ecoLimit": m.get("ecoLimit"),
            "c4timer": m.get("c4timer"),
        }, ok="已写入 CS2BotImprover 的 cfg")

    def read_botcfg(self):
        self.app.act("/api/botcfg", {"action": "read"}, ok="已从插件 cfg 读回当前设置")

    def preview_cfg(self):
        def show(result):
            lines = (result or {}).get("cfg") or []
            text = "\n".join(["// cfg/wb_match.cfg（启动时执行）", *lines]) if lines \
                else "配置已写入，可在 game/csgo/cfg/wb_match.cfg 查看"
            self.app.dialog("生成的配置", text)

        self.app.act("/api/match", {"match": self.collect(), "aim": self.app.S.get("aim"),
                                    "nades": self.app.S.get("nades")},
                     on_done=show, label="写入配置…")

    def open_bot_dir(self):
        self.app.act("/api/open", {"target": "bot"}, ok="已在资源管理器中打开 CS2BotImprover")

    def open_bot_cfg(self):
        self.app.act("/api/open", {"target": "botcfgdir"})

    def repair_plugins(self):
        self.app.act("/api/plugins/repair", {},
                     ok="已补齐换肤与强化插件，重启 CS2 生效", label="正在更新插件…")

    def resume_mods(self):
        self.app.act("/api/mods/resume", {}, ok="已恢复完整模组挂载")

    def boost_mode(self):
        self.app.act("/api/mode", {"mode": "boost"}, ok="已切到免插件强化（只挂 botprofile）")

    def check_mod(self):
        def show(result):
            result = result or {}
            if result.get("ok"):
                tail = "有更新可装 → " if result.get("newer") else "暂无更新，"
                self.app.toast(f"上游最新 {result.get('latest')}（{result.get('published')}），{tail}"
                               f"{result.get('page')}")
            else:
                self.app.toast(result.get("error") or "查询更新失败", True)

        self.app.act("/api/compat/check", {}, on_done=show, label="正在查询上游…")

    def safe_launch(self):
        self.app.act("/api/safe-launch", {"match": self.collect(), "useSteam": True},
                     ok="已摘掉插件挂载并按原版启动", label="正在启动…")


def _ver_cmp(a, b) -> int:
    import re

    def parts(text):
        return [int(x) for x in re.findall(r"\d+", str(text or ""))] or [0]

    pa, pb = parts(a), parts(b)
    for i in range(max(len(pa), len(pb))):
        d = (pa[i] if i < len(pa) else 0) - (pb[i] if i < len(pb) else 0)
        if d:
            return 1 if d > 0 else -1
    return 0
