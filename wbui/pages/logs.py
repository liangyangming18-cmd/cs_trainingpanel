# -*- coding: utf-8 -*-
"""日志页：最近 200 条操作记录。"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..widgets import Card, ScrollArea, _button, make_tree


class LogsPage:
    def __init__(self, app, parent):
        self.app = app
        pal, fonts = app.pal, app.fonts
        self.frame = ScrollArea(parent, pal)
        self.scroll = self.frame
        root = self.frame.inner
        wrap = tk.Frame(root, bg=pal["bg"])
        wrap.pack(fill="both", expand=True, padx=28, pady=(22, 28))

        head = tk.Frame(wrap, bg=pal["bg"])
        head.pack(fill="x")
        left = tk.Frame(head, bg=pal["bg"])
        left.pack(side="left")
        tk.Label(left, text="操作日志", bg=pal["bg"], fg=pal["text"],
                 font=fonts.h1).pack(anchor="w")
        tk.Label(left, text="本次及历史操作记录，排查问题先看这里", bg=pal["bg"],
                 fg=pal["text3"], font=fonts.small).pack(anchor="w", pady=(4, 0))
        _button(head, "清空", pal, fonts, self.clear, "subtle", fonts.small,
                padx=12, pady=5).pack(side="right")

        card = tk.Frame(wrap, bg=pal["card"], highlightbackground=pal["stroke"],
                        highlightthickness=1)
        card.pack(fill="both", expand=True, pady=(16, 0))
        self.tree = make_tree(card, pal, fonts,
                              [("t", "时间"), ("lv", "级别"), ("msg", "内容")],
                              [80, 70, 980], height=24)
        bar = ttk.Scrollbar(card, orient="vertical", command=self.tree.yview,
                            style="WB.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.refresh()

    def refresh(self):
        pal = self.app.pal
        self.tree.delete(*self.tree.get_children())
        logs = self.app.S.get("log") or []
        if not logs:
            self.tree.insert("", "end", values=("—", "—", "暂无记录"), tags=("mute",))
            return
        for idx, item in enumerate(logs[:200]):
            bad = item.get("level") == "error"
            self.tree.insert("", "end", values=(
                item.get("t", ""), "ERROR" if bad else "INFO", item.get("msg", "")),
                tags=("bad" if bad else ("odd" if idx % 2 == 0 else "even"),))

    def clear(self):
        self.app.act("/api/log/clear", {}, ok="日志已清空")
