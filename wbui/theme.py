# -*- coding: utf-8 -*-
"""原生界面的配色与字体（对齐 Win11 明暗两套 Fluent 色板）。"""

from __future__ import annotations

import os

DARK = {
    "bg": "#1c1c1c",
    "bg2": "#202020",
    "card": "#272727",
    "card2": "#2e2e2e",
    "ctl": "#333333",
    "ctlHover": "#3d3d3d",
    "stroke": "#3a3a3a",
    "strokeStrong": "#4d4d4d",
    "text": "#ffffff",
    "text2": "#d2d2d2",
    "text3": "#9b9b9b",
    "accent": "#60cdff",
    "accentHover": "#7ad6ff",
    "accentFg": "#000000",
    "accentSoft": "#1d3d4c",
    "sel": "#1f4a5c",
    "ok": "#6ccb5f",
    "warn": "#fce100",
    "bad": "#ff99a4",
    "badBg": "#5a2a2f",
}

LIGHT = {
    "bg": "#f3f3f3",
    "bg2": "#f9f9f9",
    "card": "#ffffff",
    "card2": "#f7f7f7",
    "ctl": "#f0f0f0",
    "ctlHover": "#e6e6e6",
    "stroke": "#e2e2e2",
    "strokeStrong": "#cccccc",
    "text": "#1b1b1b",
    "text2": "#3d3d3d",
    "text3": "#6d6d6d",
    "accent": "#0067c0",
    "accentHover": "#1975c5",
    "accentFg": "#ffffff",
    "accentSoft": "#e3eef9",
    "sel": "#d6e8f8",
    "ok": "#0f7b0f",
    "warn": "#9d5d00",
    "bad": "#c42b1c",
    "badBg": "#fde7e9",
}


def system_theme() -> str:
    """跟随 Windows 的「应用模式」：0 = 深色，1 = 浅色。"""
    if os.name != "nt":
        return "dark"
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return "light" if int(value) else "dark"
    except Exception:  # noqa: BLE001
        return "dark"


def palette(mode: str) -> dict:
    return LIGHT if mode == "light" else DARK


def resolve(mode: str) -> str:
    return system_theme() if mode == "auto" else ("light" if mode == "light" else "dark")


FONT_STACK = ("Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI",
              "Microsoft YaHei UI", "Microsoft YaHei")
MONO_STACK = ("Cascadia Mono", "Cascadia Code", "Consolas")
