#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把工作台打包成单个 exe（CS2Workbench.exe）

用法：python tools/build_exe.py
产物：dist/CS2Workbench.exe

exe 自带原生界面（wbui/）、data/ 与模组包 payload.tar.xz，第一次运行会把模组解到
exe 同目录的 mods/ 下，因此不再需要旁边的 CS2BotImprover 文件夹。
界面是 Tk 原生窗口，不打包 web/、不带 WebView2、也不会拉起浏览器。

体积：模组包用 LZMA（tar.xz）整包压缩，并只保留 CS2 用得到的
metamod 二进制（bin/win64/server.dll + metamod.2.cs2.dll），
ASP.NET Core 运行时也不进包（CSSharp 的 runtimeconfig 只要 Microsoft.NETCore.App）。
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
DIST = ROOT / "dist"
MODS_PARENT = ROOT.parent


def app_version() -> str:
    """版本号只认 server.py 里的 APP_VERSION，避免打包名和界面显示对不上。"""
    try:
        text = (ROOT / "server.py").read_text(encoding="utf-8")
        found = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', text)
        return found.group(1) if found else "1.0.0"
    except OSError:
        return "1.0.0"


APP_NAME = f"CS2 Workbench v{app_version()}"

# 打进包里的模组（不含 Panel.exe、旧面板备份）
BOT = MODS_PARENT / "CS2BotImprover"


def _pick_inv() -> Path:
    """换肤插件包按版本号取最高的一份（InventorySimulator-v3.8.3 …）。"""
    def key(p: Path) -> tuple:
        found = re.search(r"v?(\d+)\.(\d+)\.(\d+)", p.name)
        return tuple(int(x) for x in found.groups()) if found else (0, 0, 0)

    cands = [p for p in MODS_PARENT.glob("InventorySimulator*")
             if p.is_dir() and (p / "addons").is_dir()]
    return max(cands, key=key) if cands else MODS_PARENT / "InventorySimulator-v3.8.3"


INV = _pick_inv()

ICON_SIZE = 256


def make_icon(path: Path) -> None:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        print("没有 Pillow，跳过图标")
        return
    img = Image.new("RGBA", (ICON_SIZE, ICON_SIZE), (8, 8, 10, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([10, 10, ICON_SIZE - 11, ICON_SIZE - 11], outline=(255, 255, 255, 255), width=6)
    font = None
    for candidate in ("C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf"):
        try:
            font = ImageFont.truetype(candidate, 104)
            break
        except Exception:
            continue
    text = "CS2"
    if font is None:
        draw.text((46, 70), text, fill=(255, 255, 255, 255))
    else:
        box = draw.textbbox((0, 0), text, font=font)
        draw.text(((ICON_SIZE - (box[2] - box[0])) / 2 - box[0],
                   (ICON_SIZE - (box[3] - box[1])) / 2 - box[1] - 6),
                  text, font=font, fill=(255, 255, 255, 255))
    img.save(path, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"图标 → {path}")


# 只有这两个 win64 文件是 CS2 真正用得上的：
#   bin/win64/server.dll           —— Metamod 的 loader（遮蔽官方 server.dll，挂载顺序要靠它）
#   bin/win64/metamod.2.cs2.dll    —— CS2 版本的 Metamod 本体
# 同一个 bin/ 里还躺着 dota / deadlock / tf2 / css 等十几个别的游戏的二进制，共 40 MB，
# 一个字节都不用进包。
METAMOD_KEEP = {"bin/win64/server.dll", "bin/win64/metamod.2.cs2.dll"}

# CSSharp 的 runtimeconfig 只声明 Microsoft.NETCore.App，实测把 ASP.NET Core 运行时
# 整个删掉后 30 个插件照样全部 Finished loading（2026-12-13 实机验证），
# 所以这 29 MB 也不进包。
DROP_PARTS = ("Microsoft.AspNetCore.App",)


def _payload_files():
    """列出要打进包里的文件（已做过瘦身）。"""
    needed = [BOT / "addons" / "metamod", BOT / "addons" / "counterstrikesharp",
              BOT / "addons" / "BotVision", BOT / "addons" / "BotController",
              BOT / "addons" / "BotHider",
              BOT / "backup", BOT / "cfg", BOT / "overrides", INV / "addons"]
    missing = [p for p in needed if not p.exists()]
    if missing:
        raise SystemExit(f"缺少模组内容：{missing}")

    out = []
    for item in needed:
        for file in item.rglob("*"):
            if not file.is_file() or file.suffix.lower() == ".pdb":
                continue
            rel = file.relative_to(MODS_PARENT)
            posix = rel.as_posix()
            # metamod 只留 CS2 用得到的两个二进制，其余游戏的一律不进包
            if posix.startswith("CS2BotImprover/addons/metamod/"):
                tail = posix[len("CS2BotImprover/addons/metamod/"):]
                if "/" in tail and tail not in METAMOD_KEEP:
                    continue
            if any(part in posix for part in DROP_PARTS):
                continue
            out.append((file, posix))
    return out


def make_payload(path: Path) -> Path:
    """打成 .tar.xz：LZMA 整包压缩，比 zip 小一半左右。"""
    import lzma
    import tarfile
    import time

    items = _payload_files()
    raw = sum(f.stat().st_size for f, _ in items)
    t0 = time.time()
    with tarfile.open(path, "w:xz", preset=9 | lzma.PRESET_EXTREME) as tf:
        for file, posix in items:
            tf.add(file, arcname=posix)
    size = path.stat().st_size / 1048576
    print(f"模组包 → {path}（{len(items)} 个文件 {raw / 1048576:.1f} MB → {size:.1f} MB，"
          f"{time.time() - t0:.0f}s）")
    return path


def build() -> None:
    BUILD.mkdir(exist_ok=True)
    icon = BUILD / "app.ico"
    make_icon(icon)
    payload = make_payload(BUILD / "payload.tar.xz")

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--noconsole",
        "--name", APP_NAME,
        "--distpath", str(ROOT),
        "--workpath", str(BUILD / "work"),
        "--specpath", str(BUILD),
        "--add-data", f"{ROOT / 'data'};data",
        "--add-data", f"{payload};.",
        # 原生界面：Tk 控件 + 本仓库的 wbui 包
        "--collect-submodules", "wbui",
        "--hidden-import", "tkinter",
        "--hidden-import", "tkinter.ttk",
        "--hidden-import", "tkinter.font",
        # 明确排除网页壳（避免装过 pywebview 的机器把几百 MB 运行时打进来）
        "--exclude-module", "webview",
        "--exclude-module", "clr",
        "--exclude-module", "pythonnet",
        # 用不到的 stdlib，排掉能再省几 MB
        "--exclude-module", "unittest",
        "--exclude-module", "pydoc",
        "--exclude-module", "doctest",
        "--exclude-module", "lib2to3",
        "--exclude-module", "distutils",
        "--exclude-module", "setuptools",
        "--exclude-module", "pip",
        "--exclude-module", "test",
    ]
    if icon.exists():
        cmd += ["--icon", str(icon), "--add-data", f"{icon};."]
    cmd.append(str(ROOT / "server.py"))

    print("运行：" + " ".join(cmd))
    subprocess.run(cmd, check=True)
    exe = ROOT / f"{APP_NAME}.exe"
    if exe.exists():
        print(f"\n完成 → {exe}（{exe.stat().st_size / 1048576:.1f} MB）")
    else:
        raise SystemExit("打包失败，没有生成 exe")


if __name__ == "__main__":
    build()
