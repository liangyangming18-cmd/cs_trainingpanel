# -*- coding: utf-8 -*-
"""原生控件：卡片、芯片、开关、滑杆、滚动区、对话框。

全部是 Tk 自己的控件（Canvas / Frame / Button / Treeview），不加载任何网页。
"""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from . import theme


# --------------------------------------------------------------------------
# 字体
# --------------------------------------------------------------------------

class Fonts:
    def __init__(self, root: tk.Misc):
        families = set(tkfont.families(root))
        fam = next((f for f in theme.FONT_STACK if f in families), "Segoe UI")
        mono = next((f for f in theme.MONO_STACK if f in families), "Consolas")
        self.family = fam
        self.body = tkfont.Font(root=root, family=fam, size=10)
        self.small = tkfont.Font(root=root, family=fam, size=9)
        self.tiny = tkfont.Font(root=root, family=fam, size=8)
        self.bold = tkfont.Font(root=root, family=fam, size=10, weight="bold")
        self.h1 = tkfont.Font(root=root, family=fam, size=18, weight="bold")
        self.h2 = tkfont.Font(root=root, family=fam, size=13, weight="bold")
        self.h3 = tkfont.Font(root=root, family=fam, size=11, weight="bold")
        self.hero = tkfont.Font(root=root, family=fam, size=22, weight="bold")
        self.mono = tkfont.Font(root=root, family=mono, size=9)
        self.mono_sm = tkfont.Font(root=root, family=mono, size=8)
        self.mono_big = tkfont.Font(root=root, family=mono, size=15, weight="bold")


def setup_style(root: tk.Misc, pal: dict, fonts: Fonts) -> None:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure("WB.Treeview", background=pal["card"], fieldbackground=pal["card"],
                    foreground=pal["text"], borderwidth=0, relief="flat",
                    rowheight=34, font=fonts.body)
    style.map("WB.Treeview",
              background=[("selected", pal["sel"])],
              foreground=[("selected", pal["text"])])
    style.configure("WB.Treeview.Heading", background=pal["card2"], foreground=pal["text3"],
                    relief="flat", borderwidth=0, font=fonts.small, padding=(8, 6))
    style.map("WB.Treeview.Heading", background=[("active", pal["ctlHover"])])

    style.configure("WB.Vertical.TScrollbar", background=pal["ctl"],
                    troughcolor=pal["card"], bordercolor=pal["card"],
                    arrowcolor=pal["text3"], borderwidth=0, arrowsize=12, width=10)
    style.map("WB.Vertical.TScrollbar", background=[("active", pal["ctlHover"])])

    style.configure("WB.Horizontal.TProgressbar", troughcolor=pal["ctl"],
                    background=pal["accent"], borderwidth=0, thickness=6)

    style.configure("WB.TCombobox", fieldbackground=pal["ctl"], background=pal["ctl"],
                    foreground=pal["text"], arrowcolor=pal["text2"],
                    borderwidth=0, relief="flat", padding=(8, 5))
    style.map("WB.TCombobox",
              fieldbackground=[("readonly", pal["ctl"])],
              foreground=[("readonly", pal["text"])])

    root.option_add("*TCombobox*Listbox.background", pal["card2"])
    root.option_add("*TCombobox*Listbox.foreground", pal["text"])
    root.option_add("*TCombobox*Listbox.selectBackground", pal["sel"])
    root.option_add("*TCombobox*Listbox.selectForeground", pal["text"])


# --------------------------------------------------------------------------
# 基础控件
# --------------------------------------------------------------------------

def _button(parent, text, pal, fonts, command=None, kind="normal", font=None,
            padx=14, pady=7, anchor="center", state="normal") -> tk.Button:
    colors = {
        "normal": (pal["ctl"], pal["text"], pal["ctlHover"], pal["text"]),
        "ghost": (pal["card"], pal["text2"], pal["card2"], pal["text"]),
        "accent": (pal["accent"], pal["accentFg"], pal["accentHover"], pal["accentFg"]),
        "danger": ("#c42b1c", "#ffffff", "#d13438", "#ffffff"),
        "subtle": (pal["card2"], pal["text2"], pal["ctl"], pal["text"]),
    }
    bg, fg, abg, afg = colors.get(kind, colors["normal"])
    btn = tk.Button(
        parent, text=text, command=command, font=font or fonts.body,
        bg=bg, fg=fg, activebackground=abg, activeforeground=afg,
        disabledforeground=pal["text3"], relief="flat", bd=0,
        highlightthickness=0, cursor="hand2", takefocus=0,
        padx=padx, pady=pady, anchor=anchor, state=state,
    )
    return btn


class Card(tk.Frame):
    """带 1px 描边的卡片；.body 是内容区。"""

    def __init__(self, parent, pal, fonts, title: str = "", no: str = "",
                 pad: int = 16, bg: str | None = None, **kw):
        bg = bg or pal["card"]
        super().__init__(parent, bg=bg, highlightbackground=pal["stroke"],
                         highlightthickness=1, bd=0, **kw)
        self.pal, self.fonts = pal, fonts
        self.body = tk.Frame(self, bg=bg)
        row = 0
        if title:
            head = tk.Frame(self, bg=bg)
            head.pack(fill="x", padx=pad, pady=(pad - 2, 6))
            tk.Label(head, text=title, bg=bg, fg=pal["text"], font=fonts.h3).pack(side="left")
            if no:
                tk.Label(head, text=no, bg=bg, fg=pal["text3"], font=fonts.mono_sm).pack(side="right")
            row = 1
        self.body.pack(fill="both", expand=True, padx=pad, pady=(0 if title else pad, pad))


def section(parent, pal, fonts, title: str, sub: str = "", gap: int = 8) -> tk.Frame:
    """页面里的段落标题（标题 + 一句说明）。"""
    box = tk.Frame(parent, bg=pal["bg"])
    tk.Label(box, text=title, bg=pal["bg"], fg=pal["text"], font=fonts.h2,
             anchor="w").pack(fill="x")
    if sub:
        tk.Label(box, text=sub, bg=pal["bg"], fg=pal["text3"], font=fonts.small,
                 anchor="w", justify="left").pack(fill="x", pady=(3, 0))
    box.pack(fill="x", pady=(gap, 8))
    return box


def autowrap(label, container, pad=28, minimum=120):
    """跟着容器宽度自动折行，避免窄窗口里文字被裁掉。"""
    def _apply(_evt=None):
        try:
            width = container.winfo_width()
        except Exception:  # noqa: BLE001
            return
        if width > 1:
            label.configure(wraplength=max(minimum, width - pad))
    container.bind("<Configure>", _apply, add="+")
    return label


def note(parent, text, pal, fonts, bg=None, pady=(6, 0)):
    lbl = tk.Label(parent, text=text, bg=bg or pal["card"], fg=pal["text3"],
                   font=fonts.small, anchor="w", justify="left", wraplength=980)
    lbl.pack(fill="x", pady=pady)
    return lbl


def entry(parent, pal, fonts, textvariable=None, mono=False, width=30) -> tk.Entry:
    return tk.Entry(parent, textvariable=textvariable, font=fonts.mono if mono else fonts.body,
                    bg=pal["ctl"], fg=pal["text"], insertbackground=pal["text"],
                    disabledbackground=pal["card2"], disabledforeground=pal["text3"],
                    relief="flat", bd=0, highlightthickness=1,
                    highlightbackground=pal["stroke"], highlightcolor=pal["accent"],
                    width=width)


def dot(parent, pal, state="ok", size=9) -> tk.Canvas:
    colors = {"ok": pal["ok"], "warn": pal["warn"], "bad": pal["bad"], "off": pal["text3"]}
    cv = tk.Canvas(parent, width=size, height=size, bg=parent["bg"],
                   highlightthickness=0, bd=0)
    cv.create_oval(1, 1, size - 1, size - 1, fill=colors.get(state, pal["text3"]), outline="")
    return cv


class ChipRow(tk.Frame):
    """一排可切换的芯片按钮。"""

    def __init__(self, parent, pal, fonts, options, value=None, on_pick=None, per_row=6):
        super().__init__(parent, bg=parent["bg"])
        self.pal, self.fonts = pal, fonts
        self.options = list(options)
        self.value = value
        self.on_pick = on_pick
        self.buttons: dict[str, tk.Button] = {}
        self.per_row = per_row
        for idx, (key, label) in enumerate(self.options):
            btn = tk.Button(self, text=label, font=fonts.small, bd=0, relief="flat",
                            highlightthickness=1, highlightbackground=pal["stroke"],
                            cursor="hand2", takefocus=0, padx=12, pady=5,
                            command=lambda k=key: self.pick(k))
            btn.grid(row=idx // per_row, column=idx % per_row, padx=(0, 6), pady=(0, 6), sticky="w")
            self.buttons[key] = btn
        self.set(value)

    def pick(self, key):
        if key == self.value:
            return
        self.set(key)
        if self.on_pick:
            self.on_pick(key)

    def set(self, value):
        self.value = value
        for key, btn in self.buttons.items():
            on = key == value
            btn.configure(bg=self.pal["accentSoft"] if on else self.pal["ctl"],
                          fg=self.pal["accent"] if on else self.pal["text2"],
                          activebackground=self.pal["accentSoft"] if on else self.pal["ctlHover"],
                          activeforeground=self.pal["accent"] if on else self.pal["text"],
                          highlightbackground=self.pal["accent"] if on else self.pal["stroke"])


class Segmented(tk.Frame):
    def __init__(self, parent, pal, fonts, options, value=None, on_pick=None, stretch=False):
        super().__init__(parent, bg=pal["stroke"], padx=1, pady=1)
        self.pal, self.fonts = pal, fonts
        self.options = list(options)
        self.value = value
        self.on_pick = on_pick
        self.buttons: dict[str, tk.Button] = {}
        for key, label in self.options:
            btn = tk.Button(self, text=label, font=fonts.small, bd=0, relief="flat",
                            highlightthickness=0, cursor="hand2", takefocus=0,
                            padx=14, pady=5, command=lambda k=key: self.pick(k))
            btn.pack(side="left", fill="x", expand=stretch)
            self.buttons[key] = btn
        self.set(value)

    def pick(self, key):
        if key == self.value:
            return
        self.set(key)
        if self.on_pick:
            self.on_pick(key)

    def set(self, value):
        self.value = value
        for key, btn in self.buttons.items():
            on = key == value
            btn.configure(bg=self.pal["accentSoft"] if on else self.pal["card"],
                          fg=self.pal["accent"] if on else self.pal["text2"],
                          activebackground=self.pal["accentSoft"] if on else self.pal["card2"],
                          activeforeground=self.pal["accent"] if on else self.pal["text"])


class Switch(tk.Canvas):
    def __init__(self, parent, pal, value=False, on_toggle=None, width=46, height=24):
        bg = parent["bg"]
        super().__init__(parent, width=width, height=height, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.pal = pal
        self.w, self.h = width, height
        self.value = bool(value)
        self.on_toggle = on_toggle
        self.bind("<Button-1>", self._click)
        self._draw()

    def _click(self, _evt=None):
        self.value = not self.value
        self._draw()
        if self.on_toggle:
            self.on_toggle(self.value)

    def set(self, value):
        self.value = bool(value)
        self._draw()

    def _draw(self):
        self.delete("all")
        pal = self.pal
        r = self.h / 2
        track = pal["accent"] if self.value else pal["ctlHover"]
        self.create_oval(1, 1, self.h - 1, self.h - 1, fill=track, outline="")
        self.create_oval(self.w - self.h + 1, 1, self.w - 1, self.h - 1, fill=track, outline="")
        self.create_rectangle(r, 1, self.w - r, self.h - 1, fill=track, outline="")
        kr = r - 5
        cx = self.w - r if self.value else r
        self.create_oval(cx - kr, r - kr, cx + kr, r + kr,
                         fill=pal["card"] if not self.value else "#ffffff", outline="")


class Slider(tk.Canvas):
    """自绘滑杆：填充色跟主题走，拖动时回调数值。"""

    def __init__(self, parent, pal, minimum=0.0, maximum=10.0, value=0.0, step=1.0,
                 on_change=None, width=None, height=26):
        bg = parent["bg"]
        super().__init__(parent, height=height, bg=bg, highlightthickness=0, bd=0,
                         cursor="hand2")
        self.pal = pal
        self.min, self.max, self.step = float(minimum), float(maximum), float(step or 0)
        self.value = self._clamp(float(value))
        self.on_change = on_change
        self._pad = 8
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Button-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)
        if width:
            self.configure(width=width)

    def _clamp(self, v):
        v = max(self.min, min(self.max, v))
        if self.step:
            steps = round((v - self.min) / self.step)
            v = self.min + steps * self.step
        return round(v, 4)

    def _drag(self, evt):
        w = max(self.winfo_width(), 40)
        ratio = (evt.x - self._pad) / max(1, w - 2 * self._pad)
        v = self._clamp(self.min + max(0.0, min(1.0, ratio)) * (self.max - self.min))
        if v != self.value:
            self.value = v
            self._draw()
            if self.on_change:
                self.on_change(v)

    def set(self, value):
        value = self._clamp(float(value))
        if value != self.value:
            self.value = value
            self._draw()

    def _draw(self):
        self.delete("all")
        w = max(self.winfo_width(), 40)
        cy = self.winfo_height() / 2
        x0, x1 = self._pad, w - self._pad
        ratio = 0 if self.max == self.min else (self.value - self.min) / (self.max - self.min)
        x = x0 + ratio * (x1 - x0)
        self.create_line(x0, cy, x1, cy, fill=self.pal["ctlHover"], width=5, capstyle="round")
        if x > x0:
            self.create_line(x0, cy, x, cy, fill=self.pal["accent"], width=5, capstyle="round")
        self.create_oval(x - 7, cy - 7, x + 7, cy + 7, fill=self.pal["accent"], outline="")
        self.create_oval(x - 3, cy - 3, x + 3, cy + 3, fill=self.pal["accentFg"], outline="")


class ScrollArea(tk.Frame):
    """竖向滚动容器；内容放在 .inner。"""

    def __init__(self, parent, pal, bg=None):
        bg = bg or pal["bg"]
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview,
                                 style="WB.Vertical.TScrollbar")
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.bar.pack(side="right", fill="y")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.canvas.bind("<Enter>", lambda e: self._bind_wheel(True))
        self.canvas.bind("<Leave>", lambda e: self._bind_wheel(False))
        self.inner.bind("<Enter>", lambda e: self._bind_wheel(True))
        self.inner.bind("<Leave>", lambda e: self._bind_wheel(False))

    def _on_inner(self, _evt=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas(self, evt):
        self.canvas.itemconfigure(self._win, width=evt.width)

    def _bind_wheel(self, on: bool):
        if on:
            self.canvas.bind_all("<MouseWheel>", self._wheel)
        else:
            self.canvas.unbind_all("<MouseWheel>")

    def _wheel(self, evt):
        first, last = self.canvas.yview()
        if first <= 0.0 and last >= 1.0:
            return
        self.canvas.yview_scroll(int(-evt.delta / 120), "units")

    def to_top(self):
        self.canvas.yview_moveto(0)


class Progress(tk.Frame):
    """细长进度条（下载 / 安装用）。"""

    def __init__(self, parent, pal, width=420, height=6):
        super().__init__(parent, bg=pal["ctl"], height=height, width=width)
        self.pack_propagate(False)
        self._pal = pal
        self.fill = tk.Frame(self, bg=pal["accent"])
        self.fill.place(x=0, y=0, relheight=1, relwidth=0)

    def set(self, pct, bad=False):
        rel = max(0.02, min(1.0, float(pct or 0) / 100.0))
        self.fill.configure(bg="#c42b1c" if bad else self._pal["accent"])
        self.fill.place_configure(relwidth=rel)


def make_tree(parent, pal, fonts, columns, widths, height=12, show="headings") -> ttk.Treeview:
    tree = ttk.Treeview(parent, columns=[c[0] for c in columns], show=show,
                        style="WB.Treeview", height=height, selectmode="browse")
    for (key, title), width, in zip(columns, widths):
        tree.heading(key, text=title, anchor="w")
        tree.column(key, width=width, anchor="w", stretch=True)
    tree.tag_configure("odd", background=pal["card"])
    tree.tag_configure("even", background=pal["card2"])
    tree.tag_configure("bad", foreground=pal["bad"])
    tree.tag_configure("ok", foreground=pal["ok"])
    tree.tag_configure("mute", foreground=pal["text3"])
    return tree


class Dialog(tk.Toplevel):
    """纯文本对话框：看生成的 cfg、版本说明都够用。"""

    def __init__(self, app, title: str, text: str, mono=True):
        super().__init__(app.root)
        pal, fonts = app.pal, app.fonts
        self.configure(bg=pal["bg"])
        self.title(title)
        self.transient(app.root)
        self.geometry("980x620")
        self.minsize(560, 320)
        head = tk.Frame(self, bg=pal["bg"])
        head.pack(fill="x", padx=16, pady=(14, 8))
        tk.Label(head, text=title, bg=pal["bg"], fg=pal["text"], font=fonts.h3).pack(side="left")
        _button(head, "关闭", pal, fonts, self.destroy, "subtle", fonts.small,
                padx=12, pady=4).pack(side="right")
        wrap = tk.Frame(self, bg=pal["stroke"], padx=1, pady=1)
        wrap.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        body = tk.Text(wrap, bg=pal["card"], fg=pal["text2"], font=fonts.mono if mono else fonts.body,
                       relief="flat", bd=0, wrap="none", padx=12, pady=10,
                       insertbackground=pal["text"], highlightthickness=0)
        bar = ttk.Scrollbar(wrap, orient="vertical", command=body.yview,
                            style="WB.Vertical.TScrollbar")
        body.configure(yscrollcommand=bar.set)
        body.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        body.insert("1.0", text)
        body.configure(state="disabled")
        self.bind("<Escape>", lambda e: self.destroy())
        self.after(30, self._center)
        self.grab_set()

    def _center(self):
        self.update_idletasks()
        root = self.master
        x = root.winfo_rootx() + (root.winfo_width() - self.winfo_width()) // 2
        y = root.winfo_rooty() + (root.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
