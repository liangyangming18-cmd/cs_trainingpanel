# -*- coding: utf-8 -*-
"""换肤页：来源切换、T/CT 分组、武器/刀/手套列表、单件编辑、保存。"""

from __future__ import annotations

import copy
import tkinter as tk
from tkinter import ttk

from ..widgets import (Card, ScrollArea, Segmented, Slider, _button, entry, make_tree,
                       note)

RARITY_ORDER = {"covert": 5, "classified": 4, "restricted": 3, "milSpec": 2, "industrial": 1}
TEAM_NAMES = {"2": "T 匪徒", "3": "CT 警察"}


def condition(wear: float) -> str:
    if wear < 0.07:
        return "崭新出厂 FN"
    if wear < 0.15:
        return "略有磨损 MW"
    if wear < 0.38:
        return "久经沙场 FT"
    if wear < 0.45:
        return "破损不堪 WW"
    return "战痕累累 BS"


class SkinsPage:
    def __init__(self, app, parent):
        self.app = app
        pal, fonts = app.pal, app.fonts
        self.team = "2"
        self.cat = "weapons"
        self.sel: str | None = None
        self.search = ""
        self.catalog = app and __import__("server").catalog()
        self.model = {"2": {"weapons": {}}, "3": {"weapons": {}}}

        self.frame = ScrollArea(parent, pal)
        self.scroll = self.frame
        root = self.frame.inner
        wrap = tk.Frame(root, bg=pal["bg"])
        wrap.pack(fill="both", expand=True, padx=24, pady=(20, 22))

        head = tk.Frame(wrap, bg=pal["bg"])
        head.pack(fill="x")
        tk.Label(head, text="换肤", bg=pal["bg"], fg=pal["text"],
                 font=fonts.h1).pack(anchor="w")
        self.lead = tk.Label(head, text="—", bg=pal["bg"], fg=pal["text3"],
                             font=fonts.small, anchor="w")
        self.lead.pack(anchor="w", pady=(4, 0))

        # 插件未就绪提示
        self.block = tk.Frame(wrap, bg=pal["badBg"], highlightbackground=pal["bad"],
                              highlightthickness=1)
        inner = tk.Frame(self.block, bg=pal["badBg"])
        inner.pack(fill="x", padx=16, pady=12)
        self.block_title = tk.Label(inner, text="换肤插件还没就绪", bg=pal["badBg"],
                                    fg=pal["text"], font=fonts.bold, anchor="w")
        self.block_title.pack(anchor="w")
        self.block_desc = tk.Label(inner, text="", bg=pal["badBg"], fg=pal["text2"],
                                   font=fonts.small, anchor="w", justify="left",
                                   wraplength=1080)
        self.block_desc.pack(anchor="w", pady=(4, 8))
        actrow = tk.Frame(inner, bg=pal["badBg"])
        actrow.pack(anchor="w")
        _button(actrow, "一键更新插件", pal, fonts, self.fix_plugins, "accent",
                fonts.small, padx=12, pady=5).pack(side="left", padx=(0, 8))
        _button(actrow, "检查模组更新", pal, fonts, self.check_update, "subtle",
                fonts.small, padx=12, pady=5).pack(side="left")

        # 来源
        bar = tk.Frame(wrap, bg=pal["bg"])
        bar.pack(fill="x", pady=(16, 10))
        tk.Label(bar, text="皮肤来源", bg=pal["bg"], fg=pal["text3"],
                 font=fonts.small).pack(side="left", padx=(0, 8))
        self.source_seg = Segmented(bar, pal, fonts,
                                    [("site", "inventory.cstrike.app"), ("local", "本地工作台")],
                                    value=(app.S.get("skinSource") or "site"),
                                    on_pick=self.pick_source)
        self.source_seg.pack(side="left")
        _button(bar, "打开官网", pal, fonts, self.open_site, "subtle", fonts.small,
                padx=10, pady=4).pack(side="right")
        _button(bar, "从官网拉取", pal, fonts, self.pull_site, "subtle", fonts.small,
                padx=10, pady=4).pack(side="right", padx=(0, 8))
        self.site_state = tk.Label(bar, text="—", bg=pal["bg"], fg=pal["text3"],
                                   font=fonts.tiny)
        self.site_state.pack(side="right", padx=(0, 12))

        # 过滤条
        fbar = tk.Frame(wrap, bg=pal["bg"])
        fbar.pack(fill="x", pady=(0, 10))
        self.team_seg = Segmented(fbar, pal, fonts, [("2", "T 匪徒"), ("3", "CT 警察")],
                                  value=self.team, on_pick=self.pick_team)
        self.team_seg.pack(side="left")
        self.cat_seg = Segmented(fbar, pal, fonts,
                                 [("weapons", "武器"), ("knife", "刀"), ("gloves", "手套")],
                                 value=self.cat, on_pick=self.pick_cat)
        self.cat_seg.pack(side="left", padx=(10, 0))
        self.search_var = tk.StringVar()
        e = entry(fbar, pal, fonts, textvariable=self.search_var, mono=True, width=26)
        e.pack(side="left", padx=(12, 0), ipady=4)
        self.search_var.trace_add("write", lambda *_: self._on_search())
        _button(fbar, "清空", pal, fonts, self.clear_all, "subtle", fonts.small,
                padx=10, pady=4).pack(side="right")
        _button(fbar, "随机一套", pal, fonts, self.random_set, "subtle", fonts.small,
                padx=10, pady=4).pack(side="right", padx=(0, 8))

        # 列表 + 详情
        layout = tk.Frame(wrap, bg=pal["bg"])
        layout.pack(fill="both", expand=True)
        layout.columnconfigure(0, weight=1)
        layout.rowconfigure(0, weight=1)
        self.list_card = tk.Frame(layout, bg=pal["card"], highlightbackground=pal["stroke"],
                                  highlightthickness=1)
        self.list_card.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self.tree = make_tree(self.list_card, pal, fonts,
                              [("item", "物品"), ("sub", "编号 / 英文"),
                               ("skin", "当前皮肤"), ("kit", "涂装")],
                              [150, 200, 170, 70], height=12)
        bar2 = ttk.Scrollbar(self.list_card, orient="vertical", command=self.tree.yview,
                             style="WB.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=bar2.set)
        self.tree.pack(side="left", fill="both", expand=True)
        bar2.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        self.inspector = tk.Frame(layout, bg=pal["card"], width=330,
                                  highlightbackground=pal["stroke"], highlightthickness=1)
        self.inspector.grid(row=0, column=1, sticky="nse")
        self.inspector.grid_propagate(False)

        # 保存条
        savebar = tk.Frame(wrap, bg=pal["card"], highlightbackground=pal["stroke"],
                           highlightthickness=1)
        savebar.pack(fill="x", pady=(16, 0))
        sin = tk.Frame(savebar, bg=pal["card"])
        sin.pack(fill="x", padx=14, pady=12)
        tk.Label(sin, text="STEAMID64", bg=pal["card"], fg=pal["text3"],
                 font=fonts.tiny).pack(side="left", padx=(0, 8))
        self.steamid = entry(sin, pal, fonts, mono=True, width=22)
        self.steamid.pack(side="left", ipady=4)
        self.count_label = tk.Label(sin, text="0 件", bg=pal["card"], fg=pal["text2"],
                                    font=fonts.mono_sm)
        self.count_label.pack(side="left", padx=(12, 0))
        self.save_btn = _button(sin, "保存到下局库存", pal, fonts, self.save,
                                "accent", fonts.small, padx=14, pady=6)
        self.save_btn.pack(side="right")
        self.save_hint = tk.Label(sin, text="保存后游戏内 !ws 立即生效 · 期间保持工作台运行",
                                  bg=pal["card"], fg=pal["text3"], font=fonts.tiny)
        self.save_hint.pack(side="right", padx=(0, 14))

        self._render_inspector()
        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self):
        import server

        pal, fonts = self.app.pal, self.app.fonts
        S, h = self.app.S, self.app.health
        inv = S.get("inventory") or {}
        self.model = {"2": {"weapons": {}}, "3": {"weapons": {}}}
        for team in ("2", "3"):
            src = inv.get(team) or {}
            self.model[team] = {
                "weapons": copy.deepcopy(src.get("weapons") or {}),
                "knife": copy.deepcopy(src.get("knife")),
                "gloves": copy.deepcopy(src.get("gloves")),
            }

        site = (S.get("skinSource") or "site") == "site"
        self.source_seg.set("site" if site else "local")
        self.lead.configure(text="皮肤直接取自 inventory.cstrike.app 上你账号已保存的库存，进游戏自动加载"
                            if site else "使用工作台本地库存，完全离线；保存后游戏内 !ws 立即生效")
        cache = S.get("siteCache") or {}
        counts = cache.get("counts") or {}
        total = sum(int(counts.get(k) or 0) for k in ("t", "ct", "knife", "gloves"))
        self.site_state.configure(text=(
            f"{cache.get('at') or ''} 同步 · T {counts.get('t', 0)} / CT {counts.get('ct', 0)}"
            f" / 刀 {counts.get('knife', 0)} / 手套 {counts.get('gloves', 0)}") if total
            else "尚未从官网拉取")
        self.save_btn.configure(text="另存为本地库存" if site else "保存到下局库存")
        self.save_hint.configure(text="游戏里读的是官网库存，这里保存只作本地备份"
                                 if site else "保存后游戏内 !ws 立即生效 · 期间保持工作台运行")

        # 插件是否挂载
        mounted = h.get("gameinfo") in ("offline", "skin")
        if mounted:
            self.block.pack_forget()
        else:
            self.block.pack(fill="x", pady=(14, 0), before=self.source_seg.master)
            adapted = bool(h.get("cssharpAdapted"))
            self.block_title.configure(text="换肤需要先挂回插件" if adapted else "换肤插件还没就绪")
            self.block_desc.configure(text=(
                f"CounterStrikeSharp {h.get('cssharpVersion')} 已适配，但当前模式没有挂载 Metamod。"
                " 点「恢复完整模组」后启动游戏即可换肤。" if adapted else
                "皮肤由 InventorySimulator 插件在服务器端下发，需要 Metamod + CounterStrikeSharp "
                "正常加载。点左边按钮更新到适配版。"))

        if self.app.root.focus_get() is not self.steamid:
            self.steamid.delete(0, "end")
            self.steamid.insert(0, str(S.get("steamId") or ""))

        self.count_label.configure(text=f"{self._count()} 件")
        self._render_list()

    # ------------------------------------------------------------------
    def _team(self):
        return self.model[self.team]

    def _count(self):
        n = 0
        for team in ("2", "3"):
            t = self.model[team]
            n += len(t.get("weapons") or {})
            if t.get("knife"):
                n += 1
            if t.get("gloves"):
                n += 1
        return n

    def _render_list(self):
        pal = self.app.pal
        tree = self.tree
        tree.delete(*tree.get_children())
        q = self.search.strip().lower()
        rows = []
        if self.cat == "weapons":
            for w in self.catalog.get("weapons") or []:
                label = f"{w.get('nameCn','')} {w.get('nameEn','')} {w.get('def')}".lower()
                if q and q not in label and not any(
                        (p.get("name") and q in str(p.get("name")).lower())
                        or str(p.get("kit")) == q for p in w.get("paints") or []):
                    continue
                entry = (self._team().get("weapons") or {}).get(str(w["def"]))
                rows.append((
                    f"w{w['def']}", w.get("nameCn") or "",
                    f"{w['def']} · {w.get('nameEn') or ''}",
                    self._paint_label(w.get("paints") or [], entry),
                    f"#{entry['paint']}" if entry and entry.get("paint") else "—",
                ))
        elif self.cat == "knife":
            for k in self.catalog.get("knives") or []:
                if q and q not in f"{k.get('nameCn','')} {k.get('nameEn','')} {k.get('def')}".lower():
                    continue
                entry = self._team().get("knife")
                entry = entry if entry and entry.get("def") == k["def"] else None
                rows.append((
                    f"k{k['def']}", k.get("nameCn") or "",
                    f"{k['def']} · {k.get('nameEn') or ''}",
                    self._finish_label(k.get("finishes") or [], entry),
                    f"#{entry['paint']}" if entry and entry.get("paint") else "—",
                ))
        else:
            for g in self.catalog.get("gloves") or []:
                if q and q not in f"{g.get('nameCn','')} {g.get('nameEn','')} {g.get('def')}".lower():
                    continue
                entry = self._team().get("gloves")
                entry = entry if entry and entry.get("def") == g["def"] else None
                rows.append((
                    f"g{g['def']}", g.get("nameCn") or "",
                    f"{g['def']} · {g.get('nameEn') or ''}",
                    self._finish_label(g.get("finishes") or [], entry) or "默认手套",
                    f"#{entry['paint']}" if entry and entry.get("paint") else "—",
                ))

        if not rows:
            self.tree.insert("", "end", values=("没有匹配的物品", "", "", ""), tags=("mute",))
        for idx, row in enumerate(rows):
            tags = ("odd" if idx % 2 == 0 else "even",)
            self.tree.insert("", "end", iid=row[0], values=row[1:], tags=tags)
        if self.sel and self.tree.exists(self.sel):
            self.tree.selection_set(self.sel)
            self.tree.see(self.sel)
        elif rows:
            self.tree.selection_set(rows[0][0])
            self.sel = rows[0][0]
        else:
            self.sel = None
        self._render_inspector()

    def _paint_label(self, paints, entry):
        if not entry or not entry.get("paint"):
            return "未设置"
        for p in paints:
            if p.get("kit") == int(entry["paint"]):
                name = p.get("name") or ""
                return name.split(" ")[0] if name else f"#{p.get('kit')}"
        return f"#{entry['paint']}"

    def _finish_label(self, finishes, entry):
        if not entry or not entry.get("paint"):
            return "未设置"
        for f in finishes:
            if f.get("kit") == int(entry["paint"]):
                return f.get("name") or f"#{f.get('kit')}"
        return f"#{entry['paint']}"

    # ------------------------------------------------------------------
    def _on_search(self):
        self.search = self.search_var.get()
        self._render_list()

    def _on_select(self, _evt=None):
        picked = self.tree.selection()
        if picked:
            self.sel = picked[0]
            self._render_inspector()

    def pick_team(self, team):
        self.team = team
        self.sel = None
        self._render_list()
        self.count_label.configure(text=f"{self._count()} 件")

    def pick_cat(self, cat):
        self.cat = cat
        self.sel = None
        self._render_list()

    # ------------------------------------------------------------------
    def _current(self):
        if not self.sel:
            return None
        kind = self.sel[0]
        try:
            defin = int(self.sel[1:])
        except ValueError:
            return None
        team = self._team()
        if kind == "w":
            return {"kind": kind, "def": defin,
                    "entry": (team.get("weapons") or {}).get(str(defin))}
        if kind == "k":
            entry = team.get("knife")
            return {"kind": kind, "def": defin,
                    "entry": entry if entry and entry.get("def") == defin else None}
        entry = team.get("gloves")
        return {"kind": kind, "def": defin,
                "entry": entry if entry and entry.get("def") == defin else None}

    def _options(self, ctx):
        cat = self.catalog
        if ctx["kind"] == "w":
            item = next((w for w in cat.get("weapons") or [] if w["def"] == ctx["def"]), None)
            if not item:
                return None
            return {"title": item.get("nameCn"), "sub": f"DEF {item['def']} · {item.get('nameEn')}",
                      "options": [{"kit": p["kit"], "name": p.get("name"), "rarity": p.get("rarityCn"),
                                   "min": p.get("wearMin", 0), "max": p.get("wearMax", 1)}
                                  for p in item.get("paints") or []], "kind": "w"}
        if ctx["kind"] == "k":
            item = next((k for k in cat.get("knives") or [] if k["def"] == ctx["def"]), None)
            label = "刀型涂装"
        else:
            item = next((g for g in cat.get("gloves") or [] if g["def"] == ctx["def"]), None)
            label = "手套配色"
        if not item:
            return None
        return {"title": item.get("nameCn"), "sub": f"DEF {item['def']} · {item.get('nameEn')}",
                "options": [{"kit": f["kit"], "name": f.get("name"), "rarity": "",
                             "min": f.get("wearMin", 0), "max": f.get("wearMax", 1)}
                            for f in item.get("finishes") or []], "kind": ctx["kind"], "label": label}

    def _render_inspector(self):
        pal, fonts = self.app.pal, self.app.fonts
        for child in self.inspector.winfo_children():
            child.destroy()
        ctx = self._current()
        if not ctx:
            tk.Label(self.inspector, text="从左侧选择一个物品", bg=pal["card"],
                     fg=pal["text3"], font=fonts.small).pack(pady=40)
            return
        info = self._options(ctx)
        if not info:
            return
        entry_ = ctx["entry"] or {}
        head = tk.Frame(self.inspector, bg=pal["card"])
        head.pack(fill="x", padx=16, pady=(14, 6))
        tk.Label(head, text=info["title"], bg=pal["card"], fg=pal["text"],
                 font=fonts.h3).pack(anchor="w")
        tk.Label(head, text=info["sub"], bg=pal["card"], fg=pal["text3"],
                 font=fonts.tiny).pack(anchor="w", pady=(2, 0))
        _button(head, "移除", pal, fonts, self.remove_entry, "subtle", fonts.tiny,
                padx=8, pady=3).pack(anchor="e", pady=(6, 0))

        body = tk.Frame(self.inspector, bg=pal["card"])
        body.pack(fill="both", expand=True, padx=16, pady=(4, 16))

        label = {"w": "皮肤", "k": "刀型涂装", "g": "手套配色"}[ctx["kind"]]
        tk.Label(body, text=f"{label}    {len(info['options'])} 种", bg=pal["card"],
                 fg=pal["text2"], font=fonts.small).pack(anchor="w")
        values = ["— 不设置 —"] + [
            f"#{o['kit']}" + (f" · {o['name']}" if o["name"] else "")
            + (f" · {o['rarity']}" if o["rarity"] else "")
            for o in info["options"]]
        combo = ttk.Combobox(body, values=values, font=fonts.small, style="WB.TCombobox",
                             state="readonly", width=34)
        combo.pack(fill="x", pady=(6, 12), ipady=2)
        current_index = 0
        if entry_.get("paint"):
            for idx, opt in enumerate(info["options"], start=1):
                if opt["kit"] == int(entry_["paint"]):
                    current_index = idx
                    break
        combo.current(current_index)
        combo.bind("<<ComboboxSelected>>", lambda e: self._pick_paint(ctx, info, combo))

        selected = info["options"][current_index - 1] if current_index else \
            (info["options"][0] if info["options"] else {"min": 0, "max": 1})
        wear = float(entry_.get("wear") if entry_.get("wear") is not None
                     else min(selected["max"], selected["min"] + 0.03))
        top = tk.Frame(body, bg=pal["card"])
        top.pack(fill="x")
        tk.Label(top, text="磨损", bg=pal["card"], fg=pal["text2"],
                 font=fonts.small).pack(side="left")
        self.wear_label = tk.Label(top, text=f"{wear:.3f}", bg=pal["card"],
                                   fg=pal["text3"], font=fonts.mono_sm)
        self.wear_label.pack(side="right")
        self.wear = Slider(body, pal, selected["min"], selected["max"], wear, 0.001,
                           on_change=self._wear_changed)
        self.wear.pack(fill="x", pady=(4, 2))
        self.cond_label = tk.Label(body, text=condition(wear), bg=pal["card"],
                                   fg=pal["text3"], font=fonts.tiny)
        self.cond_label.pack(anchor="w", pady=(0, 10))

        self.extra_fields = {}
        if ctx["kind"] == "w":
            self.extra_fields["stattrak"] = self._field(body, "StatTrak    留空则不启用",
                                                        entry_.get("stattrak"), mono=True,
                                                        number=True)
            self.extra_fields["seed"] = self._field(body, "图案模板 Seed", entry_.get("seed"),
                                                    mono=True, number=True)
            self.extra_fields["nametag"] = self._field(body, "改名标签（20 字符内）",
                                                       entry_.get("nametag"))

    def _field(self, parent, label, value, mono=False, number=False):
        pal, fonts = self.app.pal, self.app.fonts
        box = tk.Frame(parent, bg=pal["card"])
        box.pack(fill="x", pady=(0, 8))
        tk.Label(box, text=label, bg=pal["card"], fg=pal["text2"],
                 font=fonts.small).pack(anchor="w")
        e = entry(box, pal, fonts, mono=mono)
        if value is not None and value != "":
            e.insert(0, str(value))
        e.pack(fill="x", pady=(4, 0), ipady=4)
        e.bind("<FocusOut>", lambda _e: self._apply_fields())
        e.bind("<Return>", lambda _e: self._apply_fields())
        return e

    def _apply_fields(self):
        ctx = self._current()
        if not ctx:
            return
        fields = getattr(self, "extra_fields", {})
        if not fields or ctx["kind"] != "w":
            return
        entry_ = self.model[self.team]["weapons"].get(str(ctx["def"]))
        if not entry_:
            return

        def num(widget):
            text = widget.get().strip()
            return int(text) if text.isdigit() else None

        entry_["stattrak"] = num(fields["stattrak"])
        entry_["seed"] = num(fields["seed"])
        entry_["nametag"] = fields["nametag"].get().strip() or None
        self._render_list()
        self.count_label.configure(text=f"{self._count()} 件")

    def _pick_paint(self, ctx, info, combo):
        idx = combo.current()
        if idx <= 0:
            self.remove_entry()
            return
        opt = info["options"][idx - 1]
        wear = min(opt["max"], max(opt["min"], float(self.wear.value)))
        new = {"paint": opt["kit"], "wear": round(wear, 3)}
        old = ctx["entry"] or {}
        if ctx["kind"] == "w":
            new = {**old, **new}
            self.model[self.team]["weapons"][str(ctx["def"])] = new
        else:
            key = "knife" if ctx["kind"] == "k" else "gloves"
            new["def"] = ctx["def"]
            self.model[self.team][key] = new
        self._render_list()
        self.count_label.configure(text=f"{self._count()} 件")

    def _wear_changed(self, value):
        self.wear_label.configure(text=f"{value:.3f}")
        self.cond_label.configure(text=condition(value))
        ctx = self._current()
        if not ctx:
            return
        if ctx["kind"] == "w":
            entry_ = self.model[self.team]["weapons"].get(str(ctx["def"]))
            if entry_:
                entry_["wear"] = round(value, 3)
        else:
            key = "knife" if ctx["kind"] == "k" else "gloves"
            entry_ = self.model[self.team].get(key)
            if entry_:
                entry_["wear"] = round(value, 3)
        self.count_label.configure(text=f"{self._count()} 件")

    def remove_entry(self):
        ctx = self._current()
        if not ctx:
            return
        if ctx["kind"] == "w":
            self.model[self.team].setdefault("weapons", {}).pop(str(ctx["def"]), None)
        elif ctx["kind"] == "k":
            self.model[self.team]["knife"] = None
        else:
            self.model[self.team]["gloves"] = None
        self._render_list()
        self.count_label.configure(text=f"{self._count()} 件")

    # ------------------------------------------------------------------
    def pick_source(self, source):
        if source == self.app.S.get("skinSource"):
            return
        self.app.act("/api/source", {"source": source},
                     ok="皮肤来源已切换" + ("（官网实时）" if source == "site" else "（本地库存）"))

    def pull_site(self):
        sid = self.steamid.get().strip()

        def done(result):
            result = result or {}
            counts = result.get("counts") or {}
            self.app.toast(f"已从官网拉取：T {counts.get('tag', counts.get('t', 0))} / "
                           f"CT {counts.get('ct', 0)} / 刀 {counts.get('knife', 0)} / "
                           f"手套 {counts.get('gloves', 0)}")

        self.app.act("/api/site/pull", {"steamId": sid}, on_done=done, label="正在拉取官网库存…")

    def open_site(self):
        self.app.act("/api/site/open", {})

    def random_set(self):
        def done(result):
            inv = (result or {}).get("inventory")
            if inv:
                self.app.S["inventory"] = inv
                self.refresh()
                self.app.toast("已生成随机套装，记得点保存")

        self.app.act("/api/preset", {"preset": {"rarity": "restricted"}}, on_done=done,
                     label="正在随机…")

    def clear_all(self):
        self.model = {"2": {"weapons": {}}, "3": {"weapons": {}}}
        self._render_list()
        self.count_label.configure(text=f"{self._count()} 件")

    def save(self):
        sid = self.steamid.get().strip()
        if (self.app.S.get("skinSource") or "site") == "site":
            self.app.act("/api/site/save-local", {}, ok="已另存为本地库存",
                         label="正在保存…")
            return
        self.app.act("/api/inventory", {"inventory": self.model, "steamId": sid},
                     ok="已保存，游戏内 !ws 立即生效", label="正在保存…")

    def fix_plugins(self):
        self.app.act("/api/plugins/repair", {}, ok="已补齐换肤插件，重启 CS2 生效",
                     label="正在更新插件…")

    def check_update(self):
        def done(result):
            result = result or {}
            if result.get("ok"):
                self.app.toast(f"上游最新 {result.get('latest')}（{result.get('published')}）")
            else:
                self.app.toast(result.get("error") or "查询失败", True)

        self.app.act("/api/compat/check", {}, on_done=done, label="正在查询…")
