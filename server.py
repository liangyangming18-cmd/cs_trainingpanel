#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CS2 训练工作台 · 本地服务端

把两套模组整合成一个可操作的工作台：
  · CS2-Bot-Improver      —— 强化人机 AI（离线 -insecure 人机对打）
  · CS2 InventorySimulator —— 服务器端换肤（本地 inventories.json，无需联网）

仅依赖 Python 标准库，不需要 pip 安装任何东西。
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import traceback
import urllib.parse
import urllib.request
import webbrowser
import zipfile
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
RES_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
DATA_DIR = RES_DIR / "data"

# 窗口版 exe 没有控制台，print 在 stdout 为 None 时会炸
if sys.stdout is None or sys.stderr is None:
    class _Sink:
        def write(self, *_args):
            return 0

        def flush(self):
            pass

    if sys.stdout is None:
        sys.stdout = _Sink()  # type: ignore[assignment]
    if sys.stderr is None:
        sys.stderr = _Sink()  # type: ignore[assignment]

CS2_DIRNAME = "Counter-Strike Global Offensive"

# 命令行开关：--background / --no-window = 不显示窗口（常驻模式）
_ARGS = [a.lower() for a in sys.argv[1:]]
TAKEOVER = "--takeover" in _ARGS
if "--no-browser" in _ARGS or "--background" in _ARGS:
    os.environ["WB_NO_WINDOW"] = "1"

# 「升级 / 回退」拉起的新实例：先等老进程退出，再接管端口
HANDOFF_PID = 0
if "--handoff" in _ARGS:
    _hi = _ARGS.index("--handoff")
    if len(sys.argv) > _hi + 2:
        try:
            HANDOFF_PID = int(sys.argv[_hi + 2])
        except ValueError:
            HANDOFF_PID = 0


def _writable_dir(preferred: Path) -> Path:
    """优先用 exe 所在目录（便携），不可写时退到 %LOCALAPPDATA%。"""
    for candidate in (preferred, Path(os.environ.get("LOCALAPPDATA", Path.home())) / "CS2Workbench"):
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write-test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            return candidate
        except Exception:
            continue
    return preferred


HOME_DIR = _writable_dir(APP_DIR)
STATE_PATH = HOME_DIR / "state.json"
BACKUP_DIR = HOME_DIR / "backup"
LEDGER_PATH = HOME_DIR / "ledger.json"
LEDGER_FILES = HOME_DIR / "ledger" / "files"


def _unpack_payload() -> Path | None:
    """把打进 exe 的模组包解到本地（只解一次）。

    v3.1.1 起模组包是 payload.tar.xz（LZMA 整包压缩，比 zip 小一半），
    仍然兼容旧 exe 里的 payload.zip。
    """
    tarball = RES_DIR / "payload.tar.xz"
    archive = RES_DIR / "payload.zip"
    if tarball.exists():
        src = tarball
    elif archive.exists():
        src = archive
    else:
        return None
    target = HOME_DIR / "mods"
    stamp = target / ".payload-version"
    stat = src.stat()
    version = f"{src.name}-{stat.st_size}-{int(stat.st_mtime)}"
    if stamp.exists() and stamp.read_text(encoding="utf-8", errors="ignore").strip() == version:
        return target
    try:
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True, exist_ok=True)
        if src.suffix.lower() == ".xz":
            with tarfile.open(src, "r:xz") as tf:
                try:
                    tf.extractall(target, filter="data")
                except TypeError:  # Python 3.11 之前没有 filter 参数
                    tf.extractall(target)
        else:
            with zipfile.ZipFile(src) as zf:
                zf.extractall(target)
        stamp.write_text(version, encoding="utf-8")
        print(f"模组包已释放到 {target}")
        return target
    except Exception as exc:  # noqa: BLE001
        print(f"释放模组包失败：{exc}")
        return None


INV_REL = Path("addons") / "counterstrikesharp" / "plugins" / "InventorySimulator" / "InventorySimulator.dll"


def _candidate_bases() -> list[Path]:
    """模组包可能放在哪：你自己的工作目录优先。"""
    out = []
    for base in (APP_DIR.parent.parent, APP_DIR.parent, HOME_DIR, APP_DIR):
        if base not in out:
            out.append(base)
    return out


def _inv_ver_key(path: Path) -> tuple:
    """包目录名里的版本号，用于挑最新一份（InventorySimulator-v3.8.3 → (3,8,3)）。"""
    found = re.search(r"v?(\d+)\.(\d+)\.(\d+)", path.name)
    return tuple(int(x) for x in found.groups()) if found else (0, 0, 0)


def _find_inv_pkg() -> Path | None:
    """找换肤插件包（目录名/层级都不固定，按结构认，取版本最高的那份）。"""
    best: Path | None = None
    for base in _candidate_bases():
        for cand in base.glob("InventorySimulator*"):
            if cand.is_dir() and (cand / INV_REL).exists():
                if best is None or _inv_ver_key(cand) > _inv_ver_key(best):
                    best = cand
    if best:
        return best
    # 有些包是 plugins/<版本>/addons/... 的嵌套结构
    for base in _candidate_bases():
        for cand in base.glob("InventorySimulator*"):
            if not cand.is_dir():
                continue
            for dll in cand.rglob("InventorySimulator.dll"):
                if "backup" in str(dll).lower() or len(dll.parents) < 5:
                    continue
                root = dll.parents[4]
                if (root / INV_REL).exists():
                    if best is None or _inv_ver_key(root) > _inv_ver_key(best):
                        best = root
    return best


def _resolve_mods_root() -> Path:
    """模组根目录：优先用你自己维护的那份（Panel.exe 改的就是它）。"""
    env = os.environ.get("WB_MODS_DIR", "").strip()
    if env and Path(env).is_dir():
        return Path(env)
    for base in _candidate_bases():
        if (base / "CS2BotImprover").is_dir():
            return base
    if not FROZEN and (APP_DIR / "CS2BotImprover").is_dir():
        return APP_DIR
    unpacked = _unpack_payload()
    if unpacked and (unpacked / "CS2BotImprover").is_dir():
        return unpacked
    return APP_DIR.parent


MODS_ROOT = _resolve_mods_root()
PKG_BOT = MODS_ROOT / "CS2BotImprover"
PKG_INV = _find_inv_pkg() or (MODS_ROOT / "InventorySimulator-v3.8.3")


def bot_improver_dir(state: dict | None = None) -> Path | None:
    """定位 CS2BotImprover 的原始包目录（优先用户自己那份，其次部署用的那份）。"""
    candidates: list[Path] = []
    if state:
        raw = str(state.get("botDir") or "").strip().strip('"')
        if raw:
            candidates.append(Path(raw))
    for base in (APP_DIR.parent.parent, MODS_ROOT.parent, MODS_ROOT,
                 APP_DIR.parent, APP_DIR):
        candidates.append(base / "CS2BotImprover")
    candidates.append(PKG_BOT)

    seen = set()
    for cand in candidates:
        try:
            key = str(cand.resolve()).lower()
        except Exception:  # noqa: BLE001
            key = str(cand).lower()
        if key in seen:
            continue
        seen.add(key)
        if cand.is_dir():
            return cand
    return None


def _open_in_explorer(path: Path) -> None:
    """在资源管理器里打开目录，窗口版 exe 没有控制台也照样能用。"""
    if os.name != "nt":
        webbrowser.open(path.as_uri())
        return
    try:
        os.startfile(str(path))  # noqa: S606
        return
    except Exception:  # noqa: BLE001
        pass
    try:
        subprocess.Popen(["explorer", str(path)], close_fds=True)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"无法打开资源管理器：{exc}") from exc


# 在线库存站点（InventorySimulator 的官方站点，插件可直接连）
SITE_URL = "https://inventory.cstrike.app"

# 换肤模式下需要停用的机器人插件
BOT_PLUGINS = [
    "BotAI", "BotAimImprover", "BotBuy", "BotControllerImpl", "BotHiderImpl",
    "BotRandomizer", "BotState", "NadeSystem", "RoundDamageRecap",
]

# BotHider：让 bot 用真人的名字 / SteamID（连带客户端头像）与徽章。
# 0.7.1 在 CS2 2026-11-23 之后的版本里进图必崩（tier0.dll+0xbc62c，0xc0000005），
# 上游 0.7.2 修的就是这个；工作台要求至少 HIDER_MIN_VERSION，低了自己升。
HIDER_MIN_VERSION = "0.7.2"
HIDER_FILES = (
    "addons/BotHider/bin/win64/BotHider.dll",
    "addons/BotHider/gamedata.json",
    "addons/metamod/BotHider.vdf",
    "addons/counterstrikesharp/shared/0Harmony/0Harmony.dll",
    "addons/counterstrikesharp/shared/BotHiderApi/BotHiderApi.dll",
    "addons/counterstrikesharp/shared/BotHiderApi/BotHiderApi.deps.json",
    "addons/counterstrikesharp/plugins/BotHiderImpl/BotHiderImpl.dll",
    "addons/counterstrikesharp/plugins/BotHiderImpl/BotHiderImpl.deps.json",
)

MODES = {
    "offline": {
        "label": "离线全功能",
        "desc": "强化 AI 插件 + 换肤，需要 -insecure；要求插件已适配当前 CS2",
        "gameinfo": "withbots",
    },
    "boost": {
        "label": "强化人机（免插件）",
        "desc": "只挂 botprofile 覆盖，不加载任何插件；游戏更新后依然可用",
        "gameinfo": "boost",
    },
    "skin": {
        "label": "仅换肤",
        "desc": "保留原版机器人，只开换肤插件",
        "gameinfo": "skin",
    },
    "online": {
        "label": "在线原版",
        "desc": "恢复官方匹配，不加 -insecure",
        "gameinfo": "online",
    },
}

GAMEMODES = {
    "competitive": {"label": "竞技 5v5", "gt": 0, "gm": 1, "cfg": "gamemode_competitive_offline"},
    "casual": {"label": "休闲", "gt": 0, "gm": 0, "cfg": "gamemode_casual"},
    "deathmatch": {"label": "死斗", "gt": 1, "gm": 2, "cfg": "gamemode_deathmatch"},
    "armsrace": {"label": "军备竞赛", "gt": 1, "gm": 0, "cfg": "gamemode_armsrace"},
    "rush": {"label": "冲点 Rush", "gt": 0, "gm": 1, "cfg": "gamemode_rush_offline"},
}

MAPS = [
    ("de_mirage", "荒漠迷城"), ("de_dust2", "炙热沙城 II"), ("de_inferno", "炼狱小镇"),
    ("de_ancient", "远古遗迹"), ("de_anubis", "阿努比斯"), ("de_nuke", "核子危机"),
    ("de_overpass", "死亡游乐园"), ("de_train", "列车停放站"), ("de_vertigo", "殒命大厦"),
    ("cs_office", "办公室"), ("cs_italy", "意大利"), ("de_cache", "死城之谜"),
]

DIFFICULTY_LABEL = {"Low": "简单", "Medium": "中等", "High": "困难"}

DEFAULT_STATE = {
    "schema": 1,
    "cs2Root": "",
    "steamExe": "",
    "steamId": "",
    "mode": "offline",
    "difficulty": "Medium",
    "aim": "mixed",
    "nades": "normal",
    "match": {
        "gamemode": "competitive",
        "map": "de_mirage",
        "preset": "normal",
        "loadout": "random",
        "botQuota": 10,
        "botDifficulty": 4,
        "botGrenades": False,
        "ecoLimit": 2800,
        "c4timer": 40,
        "autoMap": True,
        "cheats": True,
        "friendlyFire": True,
        "roundTime": 1.92,
        "freezeTime": 3,
        "startMoney": 800,
        "warmupTime": 0,
        "hostname": "CS2 WORKBENCH",
        "extraArgs": "",
        "applyPluginCmds": True,
    },
    "invsim": {
        "url": SITE_URL,
        "ws": True,
        "immediately": True,
        "loadout": True,
        "fallbackTeam": True,
        "spray": False,
        "stattrakIgnoreBots": False,
    },
    "skinSource": "site",
    "siteCache": {"at": "", "counts": {}, "steamId": ""},
    "inventory": {"2": {}, "3": {}},
    "guard": {"broken": False, "at": "", "module": "", "offset": "", "code": "",
              "suspended": False, "suspendedAt": "", "lastLaunch": "", "note": ""},
    "log": [],
}

_lock = threading.Lock()
RUNTIME_PORT = 8787
_last_served = 0.0
START_TS = time.time()


# --------------------------------------------------------------------------
# 状态读写
# --------------------------------------------------------------------------

def load_state() -> dict:
    state = json.loads(json.dumps(DEFAULT_STATE))
    if STATE_PATH.exists():
        try:
            data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
            for key, value in data.items():
                if isinstance(value, dict) and isinstance(state.get(key), dict):
                    state[key].update(value)
                else:
                    state[key] = value
        except Exception:
            pass
    return state


def save_state(state: dict) -> None:
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STATE_PATH)


def log(state: dict, msg: str, level: str = "info") -> None:
    entry = {"t": time.strftime("%H:%M:%S"), "level": level, "msg": msg}
    state.setdefault("log", []).insert(0, entry)
    del state["log"][200:]
    print(f"[{entry['t']}] {msg}")


# --------------------------------------------------------------------------
# 路径探测
# --------------------------------------------------------------------------

def steam_dir() -> Path | None:
    candidates = []
    if os.name == "nt":
        try:
            import winreg

            for hive, key in (
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
            ):
                try:
                    with winreg.OpenKey(hive, key) as handle:
                        for value in ("SteamPath", "InstallPath"):
                            try:
                                candidates.append(Path(winreg.QueryValueEx(handle, value)[0]))
                            except OSError:
                                pass
                except OSError:
                    pass
        except Exception:
            pass
    for drive in "CDEFGH":
        candidates += [Path(f"{drive}:/Steam"), Path(f"{drive}:/Program Files (x86)/Steam"),
                       Path(f"{drive}:/Program Files/Steam")]
    for path in candidates:
        try:
            if path and (path / "steamapps").is_dir():
                return path.resolve()
        except Exception:
            continue
    return None


def library_folders(steam: Path) -> list[Path]:
    libs = [steam]
    vdf = steam / "steamapps" / "libraryfolders.vdf"
    if vdf.exists():
        text = vdf.read_text(encoding="utf-8", errors="ignore")
        for match in re.finditer(r'"path"\s+"([^"]+)"', text):
            p = Path(match.group(1).replace("\\\\", "\\"))
            if p not in libs:
                libs.append(p)
    return libs


def detect_cs2(steam: Path | None) -> Path | None:
    if not steam:
        return None
    for lib in library_folders(steam):
        root = lib / "steamapps" / "common" / CS2_DIRNAME
        if (root / "game" / "bin" / "win64" / "cs2.exe").exists():
            return root.resolve()
    return None


def resolve_paths(state: dict) -> dict:
    steam = Path(state["steamExe"]).parent if state.get("steamExe") else steam_dir()
    root = Path(state["cs2Root"]) if state.get("cs2Root") else None
    if root and not (root / "game" / "bin" / "win64" / "cs2.exe").exists():
        root = None
    if root is None:
        root = detect_cs2(steam)
    if root:
        state["cs2Root"] = str(root)
    steam_exe = None
    if steam:
        candidate = steam / "steam.exe"
        if candidate.exists():
            steam_exe = candidate
            state["steamExe"] = str(candidate)
    return {
        "cs2Root": root,
        "csgo": (root / "game" / "csgo") if root else None,
        "exe": (root / "game" / "bin" / "win64" / "cs2.exe") if root else None,
        "steam": steam,
        "steamExe": steam_exe,
    }


def detect_steam_id(steam: Path | None) -> str:
    if not steam:
        return ""
    vdf = steam / "config" / "loginusers.vdf"
    if not vdf.exists():
        return ""
    text = vdf.read_text(encoding="utf-8", errors="ignore")
    blocks = re.findall(r'"(7656119\d{10})"\s*\{(.*?)\}', text, re.S)
    for sid, body in blocks:
        if re.search(r'"AutoLogin"\s+"1"', body):
            return sid
    return blocks[0][0] if blocks else ""


# --------------------------------------------------------------------------
# 健康检查
# --------------------------------------------------------------------------

def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def sha(path: Path) -> str:
    import hashlib

    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def plugin_version(deps: Path) -> str:
    text = read_text(deps)
    match = re.search(r'"CounterStrikeSharp\.API/([\d.]+)"', text)
    return match.group(1) if match else ""


def plugin_runtime(csgo: Path | None) -> dict:
    """读 CounterStrikeSharp 的运行日志：上一次进游戏到底加载了哪些插件。

    文件全绿不代表插件真的被加载 —— 挂载顺序错了、Metamod 没遮蔽官方 server.dll 时，
    自检也全绿但一个插件都不加载。这份日志是唯一能从磁盘上看到的「实际生效」证据。
    """
    empty = {"at": "", "loaded": 0, "plugins": [], "invsim": False, "hider": False, "file": "", "error": ""}
    if not csgo:
        return empty
    logs = csgo / "addons" / "counterstrikesharp" / "logs"
    if not logs.is_dir():
        return empty
    cands = sorted((p for p in logs.glob("log-all*.txt") if p.is_file()),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    if not cands:
        return empty
    path = cands[0]
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return empty
    loaded: list[str] = []
    at = ""
    error = ""
    for line in text.splitlines():
        stamp = line[:19]
        if re.match(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", stamp):
            at = stamp
        found = re.search(r"Finished loading plugin (.+)$", line)
        if found:
            name = found.group(1).strip()
            if name not in loaded:
                loaded.append(name)
        if "Failed to load" in line or "Unhandled exception" in line:
            error = line.strip()[-160:]
    invsim = any("InventorySimulator" in n for n in loaded)
    hider = any("BotHider" in n for n in loaded)
    return {"at": at, "loaded": len(loaded), "plugins": loaded, "invsim": invsim,
            "hider": hider, "file": path.name, "error": error}


def health(state: dict, paths: dict) -> dict:
    csgo: Path | None = paths["csgo"]
    result = {
        "found": bool(csgo and csgo.is_dir()),
        "metamod": False,
        "cssharp": False,
        "cssharpVersion": "",
        "plugins": [],
        "botPluginsDisabled": False,
        "gameinfo": "unknown",
        "overrides": "",
        "difficultyVpk": "",
        "invsim": False,
        "inventories": False,
        "cfg": False,
        "pkgBot": PKG_BOT.is_dir(),
        "pkgInv": PKG_INV.is_dir(),
    }
    if not csgo or not csgo.is_dir():
        return result

    result["metamod"] = (csgo / "addons" / "metamod" / "bin").is_dir() or (
        csgo / "addons" / "metamod_x64.vdf").exists()
    cssharp = csgo / "addons" / "counterstrikesharp"
    result["cssharp"] = (cssharp / "bin").is_dir()
    if (cssharp / "api" / "CounterStrikeSharp.API.deps.json").exists():
        result["cssharpVersion"] = plugin_version(cssharp / "api" / "CounterStrikeSharp.API.deps.json")
    result["cssharpAdapted"] = bool(result["cssharpVersion"]) and \
        ver_tuple(result["cssharpVersion"]) >= ver_tuple(MIN_CSS_VERSION)
    result["botHider"] = bothider_enabled(csgo)
    result["botHiderVersion"] = bothider_version(csgo)

    # CS2 更新后最常丢的三样：Metamod 二进制、CSS 主程序、换肤插件
    result["metamodVersion"] = installed_metamod_version(csgo)
    result["metamodOk"] = bool(result["metamodVersion"]) and \
        ver_tuple(result["metamodVersion"]) >= ver_tuple(MIN_MM_VERSION)
    inv = invsim_state(csgo)
    result["invsimVersion"] = inv["pkg"]
    result["invsimSynced"] = inv["synced"]
    result["runtimeOk"] = bool(
        (cssharp / "bin" / "win64" / "counterstrikesharp.dll").exists()
        and (cssharp / "api" / "CounterStrikeSharp.API.dll").exists()
        and (csgo / "addons" / "metamod" / "bin" / "win64" / "metamod.2.cs2.dll").exists()
        and inv["present"])

    plugins_dir = cssharp / "plugins"
    if plugins_dir.is_dir():
        result["plugins"] = sorted(p.name for p in plugins_dir.iterdir()
                                   if p.is_dir() and not p.name.endswith(".off"))
    off_dir = cssharp / "plugins_off"
    result["botPluginsDisabled"] = off_dir.is_dir() and any(off_dir.iterdir())

    gameinfo = read_text(csgo / "gameinfo.gi")
    has_meta = "csgo/addons/metamod" in gameinfo
    has_override = "csgo/overrides/botprofile.vpk" in gameinfo
    if has_meta and has_override:
        result["gameinfo"] = "offline"
    elif has_meta:
        result["gameinfo"] = "skin"
    elif has_override:
        result["gameinfo"] = "boost"
    elif (state.get("guard") or {}).get("suspended"):
        result["gameinfo"] = "suspended"
    elif gameinfo:
        result["gameinfo"] = "online"

    # 官匹相关：gameinfo.gi 是不是 Valve 原件（VAC 按哈希校验这个文件）
    result["buildId"] = game_build_id(csgo)
    try:
        raw_gi = (csgo / "gameinfo.gi").read_bytes()
    except OSError:
        raw_gi = b""
    official_gi, gi_src = gameinfo_official(csgo)
    result["gameinfoClean"] = gameinfo_is_clean(raw_gi)
    result["gameinfoOrderOk"] = gameinfo_mount_order_ok(
        raw_gi.decode("utf-8", "ignore") if raw_gi else "")
    result["gameinfoExact"] = bool(official_gi) and raw_gi == official_gi \
        and gameinfo_source_trusted(gi_src)
    result["gameinfoSource"] = gi_src
    result["modResidue"] = [n for n in MOD_RESIDUE_DIRS if (csgo / "addons" / n).is_dir()]

    vpk_dir = csgo / "overrides"
    active = vpk_dir / "botprofile.vpk"
    if active.exists():
        digest = sha(active)
        for level in ("Low", "Medium", "High"):
            candidate = vpk_dir / level / "botprofile.vpk"
            if candidate.exists() and sha(candidate) == digest:
                result["difficultyVpk"] = level
                break
        if not result["difficultyVpk"]:
            result["difficultyVpk"] = "custom"
    result["overrides"] = str(vpk_dir) if vpk_dir.exists() else ""

    result["invsim"] = (plugins_dir / "InventorySimulator" / "InventorySimulator.dll").exists() or (
        off_dir / "InventorySimulator" / "InventorySimulator.dll").exists()
    payload = build_inventory(state)
    result["inventories"] = bool(
        payload["tWeapons"] or payload["ctWeapons"] or payload["knives"] or payload["gloves"])
    result["cfg"] = (csgo / "cfg" / "wb_match.cfg").exists()
    result["skinSource"] = state.get("skinSource", "site")
    result["runtime"] = plugin_runtime(csgo)
    result["ledger"] = ledger_summary(csgo)
    result["clean"] = verify_clean(paths)
    return result


# --------------------------------------------------------------------------
# 部署
# --------------------------------------------------------------------------

CORE_DIRS = {"bin", "api", "dotnet", "shared", "lang", "source"}

# 这些目录/文件完全由模组创建，一键还原时整体移除
OWNED_ENTRIES = [
    "addons/metamod",
    "addons/metamod.vdf",
    "addons/metamod_x64.vdf",
    "addons/metamod.vpk",
    "addons/counterstrikesharp",
    "overrides",
    "backup",
]


def version_tuple(text: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", text or "")) or (0,)


def package_cssharp_version() -> str:
    return plugin_version(PKG_BOT / "addons" / "counterstrikesharp" / "api" / "CounterStrikeSharp.API.deps.json")


def installed_cssharp_version(csgo: Path) -> str:
    return plugin_version(csgo / "addons" / "counterstrikesharp" / "api" / "CounterStrikeSharp.API.deps.json")


def bothider_version(root: Path | None) -> str:
    """从 BotHider.dll 里读版本号（dll 自带 "v0.7.2 @ 49d84c5" 这样的串）。"""
    if not root:
        return ""
    dll = root / "addons" / "BotHider" / "bin" / "win64" / "BotHider.dll"
    try:
        blob = dll.read_bytes()
    except OSError:
        return ""
    found = re.search(rb"v(\d+\.\d+\.\d+) @ [0-9a-f]{7}", blob)
    return found.group(1).decode("ascii", "ignore") if found else ""


def bothider_enabled(csgo: Path | None) -> bool:
    if not csgo:
        return False
    meta = csgo / "addons" / "metamod" / "BotHider.vdf"
    impl = csgo / "addons" / "counterstrikesharp" / "plugins" / "BotHiderImpl"
    return meta.exists() and impl.is_dir()


def ensure_bothider(csgo: Path, ledger: "Ledger") -> list[str]:
    """BotHider 升级到适配版并挂回去。

    bot「名字/头像和真人一致」= 这个插件把 bot 的 persona name 与 SteamID 换成
    bot_info.json 里的真选手，客户端按 SteamID 去拿头像。
    2026-11-23 的 CS2 更新后 0.7.1 会在进图时崩在 tier0.dll+0xbc62c（0xc0000005），
    整个模组因此被工作台判成"不兼容"而隔离 —— 换肤和强化人机就一起失效了。
    上游 0.7.2 修掉了这个崩溃，所以这里从"一律禁用"改成"升级并启用"。
    """
    steps: list[str] = []
    pkg_ver = bothider_version(PKG_BOT)
    cur_ver = bothider_version(csgo)
    need_upgrade = bool(pkg_ver) and ver_tuple(pkg_ver) >= ver_tuple(HIDER_MIN_VERSION) and (
        not cur_ver or ver_tuple(cur_ver) < ver_tuple(pkg_ver))
    if need_upgrade:
        copied = 0
        for rel in HIDER_FILES:
            src = PKG_BOT / rel
            if not src.is_file():
                continue
            dst = csgo / rel
            try:
                if dst.is_file() and dst.stat().st_size == src.stat().st_size:
                    continue
            except OSError:
                pass
            ledger.put(src, dst)
            copied += 1
        if copied:
            steps.append(f"BotHider {cur_ver or '未装'} → {pkg_ver}（真人名字/头像）")

    meta = csgo / "addons" / "metamod"
    vdf_off = meta / "BotHider.vdf.disabled"
    if vdf_off.exists() and not (meta / "BotHider.vdf").exists():
        try:
            vdf_off.rename(meta / "BotHider.vdf")
            steps.append("启用 BotHider")
        except OSError:
            pass
    bin_dir = csgo / "addons" / "BotHider" / "bin" / "win64"
    bin_off = bin_dir / "BotHider.dll.off"
    if bin_off.exists() and not (bin_dir / "BotHider.dll").exists():
        try:
            bin_off.rename(bin_dir / "BotHider.dll")
            steps.append("启用 BotHider 原生模块")
        except OSError:
            pass
    plugins = csgo / "addons" / "counterstrikesharp" / "plugins"
    impl = plugins / "BotHiderImpl"
    impl_off = plugins / "BotHiderImpl.off"
    if impl_off.is_dir() and not impl.is_dir():
        try:
            shutil.move(str(impl_off), str(impl))
            steps.append("启用 BotHiderImpl")
        except OSError:
            pass
    elif impl_off.is_dir() and impl.is_dir():
        try:
            shutil.rmtree(impl_off)
        except OSError:
            pass
    return steps


def safe_join(root: Path, rel: str) -> Path | None:
    """只允许 root 内的相对路径，防止误删。"""
    if not rel or rel.startswith(("/", "\\")) or ".." in Path(rel).parts or re.match(r"^[A-Za-z]:", rel):
        return None
    target = (root / rel).resolve()
    try:
        target.relative_to(root.resolve())
    except ValueError:
        return None
    return target


class Ledger:
    """记录部署时新建 / 改写的文件，用于精确回滚与统计。"""

    def __init__(self, csgo: Path):
        self.csgo = csgo
        raw = load_ledger()
        if raw.get("csgo") != str(csgo):
            raw = {"csgo": str(csgo), "created": [], "modified": [], "dirs": [], "installedAt": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.data = raw
        self.created = set(raw.get("created", []))
        self.dirs = set(raw.get("dirs", []))
        self.modified = {m["rel"]: m for m in raw.get("modified", []) if isinstance(m, dict) and m.get("rel")}

    def rel(self, path: Path) -> str:
        return path.relative_to(self.csgo).as_posix()

    def makedirs(self, target: Path) -> None:
        missing = []
        cur = target
        while not cur.exists() and cur != self.csgo and self.csgo in cur.parents:
            missing.append(cur)
            cur = cur.parent
        for folder in reversed(missing):
            folder.mkdir(parents=True, exist_ok=True)
            try:
                self.dirs.add(self.rel(folder))
            except ValueError:
                pass

    def put(self, src: Path, dst: Path) -> None:
        self.makedirs(dst.parent)
        if dst.exists():
            rel = self.rel(dst)
            if rel not in self.modified:
                backup = LEDGER_FILES / rel
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, backup)
                self.modified[rel] = {"rel": rel, "backup": str(backup), "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        else:
            self.created.add(self.rel(dst))
        shutil.copy2(src, dst)

    def put_text(self, dst: Path, text: str, newline: str = "\n") -> None:
        self.makedirs(dst.parent)
        if dst.exists():
            rel = self.rel(dst)
            if rel not in self.modified:
                backup = LEDGER_FILES / rel
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, backup)
                self.modified[rel] = {"rel": rel, "backup": str(backup), "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        else:
            self.created.add(self.rel(dst))
        body = text.replace("\r\n", "\n")
        if newline != "\n":
            body = body.replace("\n", newline)
        dst.write_bytes(body.encode("utf-8"))

    def put_bytes(self, dst: Path, data: bytes) -> None:
        """按字节写文件：gameinfo.gi 这类会被 VAC 校验哈希的文件必须原样落盘。"""
        self.makedirs(dst.parent)
        if dst.exists():
            rel = self.rel(dst)
            if rel not in self.modified:
                backup = LEDGER_FILES / rel
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, backup)
                self.modified[rel] = {"rel": rel, "backup": str(backup),
                                      "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        else:
            self.created.add(self.rel(dst))
        dst.write_bytes(data)

    def copy_tree(self, src: Path, dst: Path) -> int:
        count = 0
        for item in src.rglob("*"):
            if item.is_dir():
                continue
            self.put(item, dst / item.relative_to(src))
            count += 1
        return count

    def track_tree(self, root: Path) -> None:
        """目录已存在（例如之前手动装过），只登记不复制。"""
        if not root.exists():
            return
        for item in root.rglob("*"):
            try:
                rel = self.rel(item)
            except ValueError:
                continue
            if "logs" in Path(rel).parts:
                continue
            if item.is_dir():
                self.dirs.add(rel)
            else:
                self.created.add(rel)

    def save(self) -> None:
        self.data["created"] = sorted(self.created)
        self.data["dirs"] = sorted(self.dirs)
        self.data["modified"] = list(self.modified.values())
        self.data["updatedAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
        save_ledger(self.data)


def load_ledger() -> dict:
    if LEDGER_PATH.exists():
        try:
            return json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_ledger(data: dict) -> None:
    try:
        LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = LEDGER_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, LEDGER_PATH)
    except Exception:
        pass


def ledger_summary(csgo: Path | None) -> dict:
    data = load_ledger()
    if not csgo or data.get("csgo") != str(csgo):
        return {"count": 0, "sizeMb": 0, "installedAt": "", "owned": 0, "groups": []}
    created = data.get("created", [])
    size = 0
    base = Path(data["csgo"])
    groups: dict[str, dict] = {}
    for rel in created:
        parts = Path(rel).parts
        if len(parts) >= 3 and parts[0] == "addons" and parts[1] == "counterstrikesharp":
            key = "/".join(parts[:3])
        elif len(parts) >= 2:
            key = "/".join(parts[:2])
        else:
            key = parts[0] if parts else "?"
        bucket = groups.setdefault(key, {"path": key, "files": 0, "bytes": 0})
        bucket["files"] += 1
        try:
            p = base / rel
            if p.is_file():
                n = p.stat().st_size
                size += n
                bucket["bytes"] += n
        except OSError:
            pass
    ordered = sorted(groups.values(), key=lambda g: -g["files"])
    for bucket in ordered:
        bucket["sizeMb"] = round(bucket["bytes"] / 1048576, 1)
        bucket.pop("bytes", None)
    # 模组目录里的旧文件本来就会随目录整体删除，只有游戏本体文件需要逐个还原
    restored = [m["rel"] for m in data.get("modified", [])
                if isinstance(m, dict) and m.get("rel")
                and not m["rel"].startswith(("addons/", "overrides/"))]
    return {
        "count": len(created),
        "sizeMb": round(size / 1048576, 1),
        "installedAt": data.get("installedAt", ""),
        "owned": sum(1 for e in OWNED_ENTRIES if (csgo / e).exists()),
        "groups": ordered,
        "modifiedCount": len(restored),
        "modified": restored[:6],
    }


def deploy_bot_package(state: dict, csgo: Path, ledger: Ledger) -> int:
    copied = 0
    upgrade_core = version_tuple(package_cssharp_version()) > version_tuple(installed_cssharp_version(csgo))
    if upgrade_core:
        current = installed_cssharp_version(csgo) or "unknown"
        backup = BACKUP_DIR / f"cssharp_{current}"
        core_src = csgo / "addons" / "counterstrikesharp"
        if core_src.is_dir() and not backup.exists():
            try:
                BACKUP_DIR.mkdir(parents=True, exist_ok=True)
                shutil.copytree(core_src, backup, dirs_exist_ok=True)
                log(state, f"已备份旧版 CSSharp 核心 → backup/cssharp_{current}")
            except Exception as exc:  # noqa: BLE001
                log(state, f"备份 CSSharp 失败（继续）：{exc}", "error")
        log(state, f"更新 CounterStrikeSharp 核心 {current} → {package_cssharp_version()}")
    for item in sorted(PKG_BOT.iterdir()):
        if item.name in ("Panel.exe", "backup", "gameinfo.gi"):
            continue
        if item.is_file():
            ledger.put(item, csgo / item.name)
            copied += 1
            continue
        if item.name != "addons":
            if item.name == "cfg":
                # cfg 里既有模组默认值，也有 Panel / 工作台调过的值：
                # 已经存在的一律保留，只补缺的文件，避免重新安装把调参清掉
                kept = 0
                for cfg_file in sorted(item.rglob("*")):
                    if cfg_file.is_dir():
                        continue
                    dst = csgo / "cfg" / cfg_file.relative_to(item)
                    if dst.exists():
                        kept += 1
                        continue
                    ledger.put(cfg_file, dst)
                    copied += 1
                if kept:
                    log(state, f"保留 {kept} 个已存在的 cfg（不覆盖你自己的调参）")
                continue
            copied += ledger.copy_tree(item, csgo / item.name)
            continue
        addons_dst = csgo / "addons"
        for sub in sorted(item.iterdir()):
            if sub.is_file():
                ledger.put(sub, addons_dst / sub.name)
                copied += 1
                continue
            if sub.name != "counterstrikesharp":
                copied += ledger.copy_tree(sub, addons_dst / sub.name)
                continue
            for core in sorted(sub.iterdir()):
                dst = addons_dst / "counterstrikesharp" / core.name
                if core.is_file():
                    if not dst.exists():
                        ledger.put(core, dst)
                        copied += 1
                    continue
                # CSSharp 核心：新版本才整体替换，否则跳过，避免降级
                if core.name in CORE_DIRS and dst.exists() and not upgrade_core:
                    continue
                copied += ledger.copy_tree(core, dst)
    return copied


def install(state: dict, paths: dict) -> dict:
    csgo: Path | None = paths["csgo"]
    if not csgo:
        raise RuntimeError("没有找到 CS2 安装目录，请先在「部署」页手动指定")

    if not PKG_BOT.is_dir():
        raise RuntimeError(f"缺少模组目录：{PKG_BOT}")
    if not PKG_INV.is_dir():
        raise RuntimeError(f"缺少模组目录：{PKG_INV}")

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    LEDGER_FILES.mkdir(parents=True, exist_ok=True)

    # 部署前先归档官方原件（按 build 存到 data/gameinfo/<build>.gi）。
    # 之后还原官匹必须按字节写回这份：VAC 会校验 gameinfo.gi 的哈希，
    # 差一行 cvar 就报「游戏文件无签名或签名无效」。
    build_id = gameinfo_capture(csgo)
    if build_id:
        log(state, f"已归档 CS2 {build_id} 的官方 gameinfo.gi")

    # 首次部署前保存原始 gameinfo.gi（旧路径，留给老台账用）
    original = BACKUP_DIR / "gameinfo.original.gi"
    if not original.exists() and (csgo / "gameinfo.gi").exists():
        shutil.copy2(csgo / "gameinfo.gi", original)
        log(state, "已备份原始 gameinfo.gi")

    ledger = Ledger(csgo)
    # 之前手动装过的部分也登记进来，保证一键还原能清干净
    for entry in ("addons/metamod", "addons/counterstrikesharp", "overrides"):
        ledger.track_tree(csgo / entry)

    copied = deploy_bot_package(state, csgo, ledger)

    # BotHider 负责 bot 的真人名字 / SteamID（客户端据此显示真人头像）。
    # 0.7.1 会在进图时崩在 tier0，0.7.2 修好了 —— 这里升级并挂回去。
    for step in ensure_bothider(csgo, ledger):
        log(state, step)

    # 换肤插件：只并入插件本体与 gamedata，不动 CSSharp 核心
    inv_plugin = PKG_INV / "addons" / "counterstrikesharp" / "plugins" / "InventorySimulator"
    if inv_plugin.is_dir():
        copied += ledger.copy_tree(inv_plugin, csgo / "addons" / "counterstrikesharp" / "plugins" / "InventorySimulator")
    inv_gamedata = PKG_INV / "addons" / "counterstrikesharp" / "gamedata" / "inventory-simulator.json"
    if inv_gamedata.exists():
        ledger.put(inv_gamedata, csgo / "addons" / "counterstrikesharp" / "gamedata" / "inventory-simulator.json")
        copied += 1

    # 备份目录（用于在线/离线切换）
    for name in ("Online", "WithBots"):
        src = PKG_BOT / "backup" / name / "gameinfo.gi"
        if src.exists():
            ledger.put(src, csgo / "backup" / name / "gameinfo.gi")

    # 装完保证挂载点齐全：游戏更新会把这两行冲掉，漏了等于白装
    added = ensure_gameinfo_mounts(csgo, ledger)
    if added:
        log(state, "已补回 gameinfo 挂载点：" + "、".join(added))

    ledger.save()
    log(state, f"部署完成，写入 {copied} 个文件")
    sanitize_invsim(csgo, state)
    return {"copied": copied, "ledger": ledger_summary(csgo)}


def _sync_tree(ledger: Ledger, src: Path, dst: Path) -> int:
    """把 src 里缺失或大小不同的文件补进 dst（大小相同就认为已就绪，省得反复备份）。"""
    count = 0
    for item in src.rglob("*"):
        if not item.is_file():
            continue
        target = dst / item.relative_to(src)
        try:
            if target.exists() and target.stat().st_size == item.stat().st_size:
                continue
        except OSError:
            pass
        ledger.put(item, target)
        count += 1
    return count


def repair_plugins(state: dict, paths: dict) -> dict:
    """CS2 更新后一键复原运行时：CSS 核心 + Metamod + 换肤插件 + gameinfo 挂载点。

    CS2 大版本更新会干三件坏事，缺一件插件就整片失效：
      1. 把 gameinfo.gi 换回官方版 —— Metamod 不再被加载；
      2. 清掉 addons 下的二进制 —— CounterStrikeSharp 只剩空壳；
      3. 让旧版 Metamod 钩不住新 server.dll。
    这里按顺序全部补回去，但不动 counterstrikesharp/configs 与用户库存配置。
    """
    csgo: Path | None = paths.get("csgo")
    if not csgo or not csgo.is_dir():
        raise RuntimeError("没有找到 CS2 安装目录")
    src = PKG_BOT / "addons" / "counterstrikesharp"
    if not src.is_dir():
        raise RuntimeError(f"模组包不完整：{src}")

    dst = csgo / "addons" / "counterstrikesharp"
    ledger = Ledger(csgo)
    copied = 0
    steps: list[str] = []

    # 1) CounterStrikeSharp 核心：dotnet 运行时也补，缺了 API 一样加载不了
    for sub in ("bin", "api", "shared", "lang", "source", "dotnet"):
        s = src / sub
        if not s.is_dir():
            continue
        count = _sync_tree(ledger, s, dst / sub)
        copied += count
        if count:
            steps.append(f"CSS {sub} {count}")
    gamedata = src / "gamedata" / "gamedata.json"
    if gamedata.exists():
        ledger.put(gamedata, dst / "gamedata" / "gamedata.json")
        copied += 1

    # 2) Metamod 二进制（旧 build 钩不住 1.42.0.1 的 server.dll）
    meta_root = csgo / "addons" / "metamod"
    meta_root.mkdir(parents=True, exist_ok=True)
    meta_bin = PKG_BOT / "addons" / "metamod" / "bin" / "win64"
    if meta_bin.is_dir():
        count = _sync_tree(ledger, meta_bin, meta_root / "bin" / "win64")
        copied += count
        if count:
            steps.append(f"Metamod {package_metamod_version() or ''}".strip())

    # 3) 插件加载用的 vdf
    for name in ("metamod.vdf", "metamod_x64.vdf"):
        s = PKG_BOT / "addons" / name
        if s.exists():
            ledger.put(s, csgo / "addons" / name)
            copied += 1
    for name in ("counterstrikesharp.vdf", "BotController.vdf", "BotVision.vdf", "RayTrace.vdf"):
        s = PKG_BOT / "addons" / "metamod" / name
        if s.exists() and not (meta_root / name).exists():
            ledger.put(s, meta_root / name)
            copied += 1

    # 4) gameinfo 挂载点：游戏更新最容易丢的就是这两行
    added = ensure_gameinfo_mounts(csgo, ledger)
    if added:
        steps.append("gameinfo " + "+".join(item.rsplit("/", 1)[-1] for item in added))

    # 5) 换肤插件本体与签名库
    inv_plugin = PKG_INV / "addons" / "counterstrikesharp" / "plugins" / "InventorySimulator"
    if inv_plugin.is_dir():
        count = _sync_tree(ledger, inv_plugin, dst / "plugins" / "InventorySimulator")
        copied += count
        if count:
            steps.append(f"换肤 {invsim_version(PKG_INV) or ''}".strip())
    inv_gamedata = PKG_INV / "addons" / "counterstrikesharp" / "gamedata" / "inventory-simulator.json"
    if inv_gamedata.exists():
        ledger.put(inv_gamedata, dst / "gamedata" / "inventory-simulator.json")
        copied += 1

    # 6) BotHider：升级到适配版并挂回去（bot 的真人名字 / 头像）
    for item in ensure_bothider(csgo, ledger):
        steps.append(item)
        copied += 1

    ledger.save()

    # 挂载点补回去以后，运行模式要和 gameinfo 实际内容对得上，
    # 否则界面写着「在线原版」却挂着 Metamod，启动参数会不对。
    mounts_now = gameinfo_mounts(csgo)
    derived = ("offline" if mounts_now["metamod"] and mounts_now["botprofile"]
               else "boost" if mounts_now["botprofile"]
               else "skin" if mounts_now["metamod"]
               else "online")
    if state.get("mode") != derived:
        state["mode"] = derived
        try:
            save_state(state)
        except Exception:  # noqa: BLE001
            pass

    version = installed_cssharp_version(csgo)
    metamod = installed_metamod_version(csgo)
    inv = invsim_state(csgo)
    log(state, f"插件兼容修复完成：CSS {version} / Metamod {metamod} / 换肤 {inv['pkg']}，"
               f"写入 {copied} 个文件")
    return {
        "copied": copied,
        "cssharp": version,
        "metamod": metamod,
        "invsim": inv["pkg"],
        "invsimSynced": inv["synced"],
        "steps": steps,
        "adapted": ver_tuple(version) >= ver_tuple(MIN_CSS_VERSION),
        "metamodOk": ver_tuple(metamod) >= ver_tuple(MIN_MM_VERSION),
        "gameinfo": gameinfo_mounts(csgo),
    }


def uninstall(state: dict, paths: dict) -> dict:
    """一键还原：把 game/csgo 里所有模组相关内容删掉，恢复官方 gameinfo。"""
    csgo: Path | None = paths["csgo"]
    if not csgo:
        raise RuntimeError("没有找到 CS2 安装目录")
    if not (csgo / "gameinfo.gi").exists():
        raise RuntimeError("找不到 game/csgo/gameinfo.gi，目录可能不对")

    ledger = Ledger(csgo)
    # 还原前先把 Valve 原件读进内存（csgo/backup 稍后会被整体删掉）。
    # 不能再拿模组自带的 backup/Online/gameinfo.gi 顶上：那份比原件多一行
    # "cl_interp_parallel"，哈希对不上就会被 VAC 判成「文件无签名」。
    official, official_src = gameinfo_official(csgo)

    # 先确保插件处于启用位置（否则 plugins_off 里的文件会漏掉）
    try:
        if (csgo / "addons" / "counterstrikesharp" / "plugins_off").is_dir():
            set_plugins_enabled(state, paths, True)
    except Exception:
        pass

    removed_files = 0
    freed = 0
    for entry in list(OWNED_ENTRIES) + ["addons/counterstrikesharp/plugins_off"]:
        target = safe_join(csgo, entry)
        if not target or not target.exists():
            continue
        try:
            if target.is_dir():
                for item in target.rglob("*"):
                    if item.is_file():
                        removed_files += 1
                        try:
                            freed += item.stat().st_size
                        except OSError:
                            pass
                shutil.rmtree(target)
            else:
                removed_files += 1
                freed += target.stat().st_size
                target.unlink()
        except Exception as exc:  # noqa: BLE001
            log(state, f"删除 {entry} 失败：{exc}", "error")

    # 工作台写入的 cfg（wb_ 前缀一定是我们的）
    for cfg in list((csgo / "cfg").glob("wb_*.cfg")):
        try:
            freed += cfg.stat().st_size
            cfg.unlink()
            removed_files += 1
        except OSError:
            pass
    for cfg in list((csgo / "cfg").glob("gamemode_*_server.cfg")):
        try:
            if "CS2 WORKBENCH" in read_text(cfg)[:800]:
                freed += cfg.stat().st_size
                cfg.unlink()
                removed_files += 1
        except OSError:
            pass

    # 还原被模组覆盖的游戏本体文件（cfg/gamemode_*.cfg 等）
    restored_files = 0
    for rec in load_ledger().get("modified", []):
        rel = rec.get("rel") if isinstance(rec, dict) else ""
        backup = Path(rec.get("backup", "")) if isinstance(rec, dict) else None
        if not rel or rel.startswith(("addons/", "overrides/", "backup/")):
            continue
        name = Path(rel).name
        if rel.startswith("cfg/") and (name.startswith("wb_") or name.endswith("_server.cfg")):
            continue
        if rel == "gameinfo.gi":
            # 单独按官方原件还原；台账里那份备份多半也是被改过的
            continue
        dst = safe_join(csgo, rel)
        if not dst or not backup or not backup.is_file():
            continue
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup, dst)
            restored_files += 1
        except OSError as exc:
            log(state, f"还原 {rel} 失败：{exc}", "error")

    # 还原 gameinfo.gi：优先写回按字节归档的官方原件
    gi_path = csgo / "gameinfo.gi"
    restored = False
    if official:
        try:
            gi_path.write_bytes(official)
            restored = True
            log(state, "gameinfo.gi 已还原为"
                       + ("官方原件" if gameinfo_source_trusted(official_src) else "干净版本")
                       + f"（{official_src}）")
        except OSError as exc:
            log(state, f"还原 gameinfo.gi 失败：{exc}", "error")
    if not restored:
        # 没归档到原件：至少把两条挂载删掉，剩下交给 Steam 校验
        try:
            text = gameinfo_drop_item(gameinfo_drop_item(read_text(gi_path),
                                                         "csgo/addons/metamod"),
                                      "csgo/overrides/botprofile.vpk")
            if text:
                gi_path.write_bytes(text.encode("utf-8"))
                restored = True
                log(state, "已去掉 gameinfo 挂载，但没有官方原件可比对："
                           "进官匹前请点「Steam 校验 CS2 文件」", "error")
        except OSError as exc:
            log(state, f"改写 gameinfo.gi 失败：{exc}", "error")
    if not restored:
        log(state, "没有找到官方 gameinfo.gi，请用 Steam「验证文件完整性」修复", "error")

    try:
        current = gi_path.read_bytes()
    except OSError:
        current = b""
    # exact = 与归档原件逐字节一致（官匹一定过）；clean = 至少没有挂载行
    exact = bool(official) and current == official and gameinfo_source_trusted(official_src)
    clean = gameinfo_is_clean(current)
    if clean and not exact:
        log(state, "gameinfo.gi 已不含挂载行，但没归档到官方原件可比对："
                   "如果官匹仍提示「文件无签名」，点「Steam 校验 CS2 文件」重下一份", "error")

    # addons 下还有 Metamod 插件（BotController / BotHider / BotVision…），
    # 按台账判断是否是我们写入的，是就一并清掉
    addons = csgo / "addons"
    created_set = set(load_ledger().get("created", []))
    if addons.is_dir() and created_set:
        for child in list(addons.iterdir()):
            rel = child.relative_to(csgo).as_posix()
            ours = any(item == rel or item.startswith(rel + "/") for item in created_set)
            if not ours:
                continue
            try:
                if child.is_dir():
                    for item in child.rglob("*"):
                        if item.is_file():
                            removed_files += 1
                            freed += item.stat().st_size
                    shutil.rmtree(child)
                else:
                    removed_files += 1
                    freed += child.stat().st_size
                    child.unlink()
            except Exception as exc:  # noqa: BLE001
                log(state, f"删除 {rel} 失败：{exc}", "error")

    # 插件运行时自己建的数据目录（logs / config.json / gamedata.json），台账里没有
    for name in MOD_RESIDUE_DIRS:
        target = addons / name
        if not target.is_dir():
            continue
        try:
            for item in target.rglob("*"):
                if item.is_file():
                    removed_files += 1
                    try:
                        freed += item.stat().st_size
                    except OSError:
                        pass
            shutil.rmtree(target)
        except Exception as exc:  # noqa: BLE001
            log(state, f"删除 addons/{name} 失败：{exc}", "error")

    # 清空 addons 目录（如果只剩空壳）
    if addons.is_dir():
        for leftover in list(addons.iterdir()):
            try:
                if leftover.is_dir() and not any(leftover.rglob("*")):
                    leftover.rmdir()
            except OSError:
                pass
        try:
            addons.rmdir()
        except OSError:
            pass

    state["mode"] = "online"
    state.setdefault("guard", {}).update({"broken": False, "suspended": False, "note": ""})
    ledger.save()
    leftovers = [e for e in OWNED_ENTRIES if (csgo / e).exists()]
    log(state, f"已还原官方状态：删除 {removed_files} 个模组文件（约 {freed / 1048576:.1f} MB），还原 {restored_files} 个本体文件")
    return {
        "removedFiles": removed_files,
        "restoredFiles": restored_files,
        "freedMb": round(freed / 1048576, 1),
        "restoredGameinfo": restored,
        "gameinfoExact": exact,
        "gameinfoClean": clean,
        "gameinfoSource": official_src,
        "buildId": game_build_id(csgo),
        "needsSteamVerify": not exact,
        "leftovers": leftovers,
    }


def verify_clean(paths: dict) -> dict:
    csgo: Path | None = paths["csgo"]
    if not csgo:
        return {"clean": False, "issues": ["未找到 CS2 目录"], "gameinfoExact": False}
    issues = []
    gameinfo = csgo / "gameinfo.gi"
    official, source = gameinfo_official(csgo)
    exact = False
    if not gameinfo.exists():
        issues.append("gameinfo.gi 缺失")
    else:
        try:
            raw = gameinfo.read_bytes()
        except OSError:
            raw = b""
        text = raw.decode("utf-8", "ignore")
        exact = bool(official) and raw == official
        has_meta = "addons/metamod" in text
        has_override = "csgo/overrides/" in text
        if has_meta:
            issues.append("gameinfo.gi 仍挂载 metamod")
        if has_override:
            issues.append("gameinfo.gi 仍引用 overrides")
        if not has_meta and not has_override and not exact:
            issues.append("gameinfo.gi 与官方原件不一致（官匹会报「文件无签名」，点「Steam 校验 CS2 文件」）")
    for entry in OWNED_ENTRIES:
        if (csgo / entry).exists():
            issues.append(f"仍存在 {entry}")
    for name in MOD_RESIDUE_DIRS:
        if (csgo / "addons" / name).is_dir():
            issues.append(f"仍存在 addons/{name}")
    for cfg in (csgo / "cfg").glob("wb_*.cfg"):
        issues.append(f"仍存在 cfg/{cfg.name}")
    return {"clean": not issues, "issues": issues,
            "gameinfoExact": exact, "gameinfoSource": source}


def open_steam_validate(app_id: str = "730") -> None:
    """调起 Steam 的本地文件校验（会把被改过的 gameinfo.gi 重下一份）。"""
    url = f"steam://validate/{app_id}"
    if os.name == "nt":
        try:
            os.startfile(url)  # noqa: S606
            return
        except OSError:
            pass
    webbrowser.open(url)


def repair_online(state: dict, paths: dict) -> dict:
    """官匹修复：gameinfo.gi 写回 Valve 原件 + 清掉插件运行残留。"""
    csgo: Path | None = paths["csgo"]
    if not csgo:
        raise RuntimeError("没有找到 CS2 安装目录")
    steps: list[str] = []
    gi_path = csgo / "gameinfo.gi"
    official, source = gameinfo_official(csgo)
    try:
        raw = gi_path.read_bytes()
    except OSError:
        raw = b""
    if official and raw != official:
        gi_path.write_bytes(official)
        steps.append(f"gameinfo.gi 已写回官方原件（{source}）")
    elif not official:
        text = read_text(gi_path)
        stripped = text
        for item in GAMEINFO_MOD_ITEMS:
            stripped = gameinfo_drop_item(stripped, item)
        if stripped and stripped != text:
            gi_path.write_bytes(stripped.encode("utf-8"))
            steps.append("gameinfo.gi 已去掉模组挂载（没归档到原件，建议再校验一次）")

    addons = csgo / "addons"
    removed = 0
    for name in MOD_RESIDUE_DIRS:
        target = addons / name
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
            removed += 1
    if removed:
        steps.append(f"清掉 {removed} 个插件运行目录")
    if addons.is_dir():
        try:
            if not any(addons.iterdir()):
                addons.rmdir()
        except OSError:
            pass

    try:
        raw_now = gi_path.read_bytes()
    except OSError:
        raw_now = b""
    # exact = 与归档原件逐字节一致（官匹一定过）；clean = 至少没有挂载行
    exact = bool(official) and raw_now == official and gameinfo_source_trusted(source)
    clean = gameinfo_is_clean(raw_now)
    leftovers = [e for e in OWNED_ENTRIES if (csgo / e).exists()]
    if exact:
        steps.append("gameinfo.gi 与官方原件逐字节一致，可以直接进官匹")
    elif clean:
        steps.append("gameinfo.gi 已不含挂载，但和归档原件不一致：点「Steam 校验 CS2 文件」再确认")
    else:
        steps.append("gameinfo.gi 仍是模组版本，点「Steam 校验 CS2 文件」重下一份")
    if leftovers:
        steps.append("还有残留：" + "、".join(leftovers) + "，先点「一键删除全部模组文件」")
    log(state, "官匹修复：" + ("；".join(steps) if steps else "本来就是干净的"))
    return {"steps": steps, "exact": exact, "clean": clean, "source": source,
            "buildId": game_build_id(csgo), "leftovers": leftovers,
            "needsSteamVerify": not exact}


# --------------------------------------------------------------------------
# 模式 / 难度
# --------------------------------------------------------------------------

# --------------------------------------------------------------------------
# gameinfo 官方原件
# --------------------------------------------------------------------------
# 官匹（VAC）按哈希校验 csgo/gameinfo.gi。旧版「一键删除全部模组文件」写回的是
# 模组自带的 backup/Online/gameinfo.gi，而那份模板比 Valve 原件多一行
# "cl_interp_parallel" "1"（30 字节），哈希对不上就直接报
# 「系统检测到您的一些游戏文件无签名或签名无效，您将无法加入 VAC 安全服务器」。
# 现在改法：每台机器见过的「干净 gameinfo」按 build 号归档成原件，
# 还原时按字节写回；模式切换只在原件上增删我们自己的挂载行。

GAMEINFO_MOD_ITEMS = ("csgo/addons/metamod", "csgo/overrides/botprofile.vpk")

# 插件运行时自己建的目录（日志 / config / gamedata），不在台账里，删模组时要单独清
MOD_RESIDUE_DIRS = ("BotController", "BotHider", "BotVision",
                    "BotAimImprover", "BotRandomizer", "BotState", "BotBuy")


def game_build_id(csgo: Path | None) -> str:
    """CS2 的 ClientVersion（例如 2000951），gameinfo 原件按它归档。"""
    text = read_text(csgo / "steam.inf") if csgo else ""
    found = re.search(r"ClientVersion=(\S+)", text or "")
    return found.group(1) if found else ""


def gameinfo_dir() -> Path:
    return DATA_DIR / "gameinfo"


def gameinfo_is_clean(text: "str | bytes") -> bool:
    """不含任何模组挂载 = Valve 原件（至少没被动过挂载）。"""
    if isinstance(text, bytes):
        text = text.decode("utf-8", "ignore")
    if not text or len(text) < 1000:
        return False
    return not any(item in text for item in GAMEINFO_MOD_ITEMS)


def gameinfo_cache_file(csgo: Path | None, build: str = "") -> Path:
    build = build or game_build_id(csgo)
    return gameinfo_dir() / f"{build or 'unknown'}.gi"


def gameinfo_is_mod_template(raw: bytes) -> bool:
    """和模组自带模板一模一样 = 多半是旧版「还原官方」留下的，不能当 Valve 原件。

    v2.4.1 就是把 backup/Online/gameinfo.gi（比原件多一行 cl_interp_parallel）
    写回去，才让官匹报「文件无签名」。这种文件不能进原件归档，否则会二次污染。
    """
    if not raw:
        return False
    for name in ("Online", "WithBots"):
        item = PKG_BOT / "backup" / name / "gameinfo.gi"
        try:
            tpl = item.read_bytes()
        except OSError:
            continue
        if tpl == raw:
            return True
        text = tpl.decode("utf-8", "ignore")
        for mark in GAMEINFO_MOD_ITEMS:
            text = gameinfo_drop_item(text, mark)
        if text.encode("utf-8") == raw:
            return True
    return False


def gameinfo_capture(csgo: Path | None, force: bool = False) -> str:
    """看到一个干净的 gameinfo.gi 就按当前 build 归档成官方原件，返回 build 号。"""
    if not csgo:
        return ""
    try:
        raw = (csgo / "gameinfo.gi").read_bytes()
    except OSError:
        return ""
    if not gameinfo_is_clean(raw) or gameinfo_is_mod_template(raw):
        return ""
    build = game_build_id(csgo)
    dst = gameinfo_cache_file(csgo, build)
    try:
        if force or not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_suffix(".tmp")
            tmp.write_bytes(raw)
            os.replace(tmp, dst)
    except OSError:
        return ""
    return build


def gameinfo_official(csgo: Path | None) -> tuple[bytes, str]:
    """返回 (官方原件字节, 来源)。优先当前 build 的归档，其次当前干净文件，最后旧归档。"""
    if not csgo:
        return b"", ""
    build = game_build_id(csgo)
    cached = gameinfo_cache_file(csgo, build)
    if cached.is_file():
        try:
            raw = cached.read_bytes()
            if gameinfo_is_clean(raw):
                return raw, f"归档原件 {build or '?'}"
        except OSError:
            pass
    try:
        raw = (csgo / "gameinfo.gi").read_bytes()
    except OSError:
        raw = b""
    if gameinfo_is_clean(raw):
        try:
            dst = gameinfo_cache_file(csgo, build)
            if not dst.exists() and not gameinfo_is_mod_template(raw):
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(raw)
        except OSError:
            pass
        return raw, "当前文件（未比对）"
    try:
        for item in sorted(gameinfo_dir().glob("*.gi")):
            raw = item.read_bytes()
            if gameinfo_is_clean(raw):
                return raw, f"旧归档 {item.stem}（与当前 build {build or '?'} 不一致）"
    except OSError:
        pass
    return b"", ""


def gameinfo_source_trusted(source: str) -> bool:
    """只有按 build 归档过的原件才算「逐字节可信」；当前文件可能本身就是旧模板。"""
    return source.startswith("归档原件")


def _gameinfo_nl(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _gameinfo_csgo_anchor(lines: list[str]) -> int | None:
    """`Game csgo` 那一行的下标（SearchPaths 里官方本体那一行）。"""
    for i, line in enumerate(lines):
        tokens = line.replace("\t", " ").split()
        if len(tokens) == 2 and tokens[0] == "Game" and tokens[1] == "csgo":
            return i
    return None


def gameinfo_mount_order_ok(text: str) -> bool:
    """两条挂载行必须在 `Game csgo` **之前**，否则 Metamod 等于没装。

    引擎解析 `bin/win64/server.dll` 是按 SearchPaths 顺序找的：`Game csgo`
    排在前面就命中官方那个 34MB 的 server.dll，Metamod 的 loader 永远遮蔽不上，
    于是 addons 里的插件（换肤、强化 AI、真人身份）一个都不加载 ——
    游戏照常能玩，但就是「没皮肤、人机没变强」。
    v2.4.2 把两行插在 `Game core` 后面，正好踩了这个坑（v2.5.1 修正）。
    """
    if not text:
        return False
    nl = _gameinfo_nl(text)
    lines = text.split(nl)
    anchor = _gameinfo_csgo_anchor(lines)
    if anchor is None:
        return False
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("Game") and any(item in stripped for item in GAMEINFO_MOD_ITEMS):
            if i > anchor:
                return False
    return True


def gameinfo_add_items(text: str, items) -> str:
    """补挂载行：插在 `Game csgo` 前面，和模组自带模板的顺序一致。

    位置比「有没有」更要紧：写在 `Game csgo` 后面时，文件看着完全正确、
    自检也全绿，但进游戏一个插件都不加载。
    """
    missing = [item for item in items if item not in text]
    if not missing:
        return text
    nl = _gameinfo_nl(text)
    lines = text.split(nl)
    anchor = _gameinfo_csgo_anchor(lines)
    if anchor is None:
        # 没有 `Game csgo`（异常/精简过的文件）：退回 `Game core` 后面兜底
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("Game") and "core" in stripped:
                anchor = i + 1
                break
    if anchor is None:
        return text
    lines[anchor:anchor] = [f"\t\t\tGame\t{item}" for item in missing]
    return nl.join(lines)


def gameinfo_reorder_mounts(text: str, items) -> str:
    """把已有的挂载行挪到 `Game csgo` 前面，其余字节原样保留。"""
    nl = _gameinfo_nl(text)
    lines = text.split(nl)
    existing = [item for item in items
                if any(item in line and line.strip().startswith("Game") for line in lines)]
    if not existing:
        return text
    kept = [line for line in lines
            if not (line.strip().startswith("Game")
                    and any(item in line for item in GAMEINFO_MOD_ITEMS))]
    anchor = _gameinfo_csgo_anchor(kept)
    if anchor is None:
        return text
    kept[anchor:anchor] = [f"\t\t\tGame\t{item}" for item in existing]
    return nl.join(kept)


def gameinfo_add_item(text: str, item: str) -> str:
    """在 SearchPaths 里补一条 Game 挂载，保留原文件的换行风格。"""
    return gameinfo_add_items(text, (item,))


def gameinfo_drop_item(text: str, item: str) -> str:
    """删掉某条挂载行，其它字节原样保留（与 add 严格对称，可还原到原件）。"""
    if item not in text:
        return text
    nl = _gameinfo_nl(text)
    lines = [line for line in text.split(nl)
             if not (item in line and line.strip().startswith("Game"))]
    return nl.join(lines)


def gameinfo_text(kind: str, csgo: Path | None = None) -> str:
    """按模式生成 gameinfo.gi：以 Valve 原件为底，只增删我们自己的两条挂载。"""
    wants = {
        "online": (),
        "boost": ("csgo/overrides/botprofile.vpk",),
        "skin": ("csgo/addons/metamod",),
        "withbots": ("csgo/overrides/botprofile.vpk", "csgo/addons/metamod"),
    }.get(kind, ())
    raw, _source = gameinfo_official(csgo)
    if raw:
        text = raw.decode("utf-8", "ignore")
    else:
        # 没抓到原件：只能用模组模板兜底（可能和当前 CS2 的原件差几个字节，
        # 挂着模组没关系，但还原官匹时必须走 Steam 校验）
        name = "Online" if kind == "online" else "WithBots"
        text = read_text(PKG_BOT / "backup" / name / "gameinfo.gi")
        if not text:
            text = read_text(BACKUP_DIR / "gameinfo.original.gi")
        if not text:
            raise RuntimeError("找不到 gameinfo.gi 原件，也无法读取模组模板（请用 Steam 校验游戏文件）")
    for item in GAMEINFO_MOD_ITEMS:
        text = gameinfo_drop_item(text, item)
    # 一次插入整块：顺序固定为 overrides → metamod，且都在 `Game csgo` 之前
    return gameinfo_add_items(text, wants)


def set_plugins_enabled(state: dict, paths: dict, enabled: bool) -> None:
    cssharp = paths["csgo"] / "addons" / "counterstrikesharp"
    plugins = cssharp / "plugins"
    parked = cssharp / "plugins_off"
    plugins.mkdir(parents=True, exist_ok=True)
    if enabled:
        if parked.is_dir():
            for item in list(parked.iterdir()):
                target = plugins / item.name
                if target.exists():
                    if target.is_dir():
                        shutil.rmtree(target)
                    else:
                        target.unlink()
                shutil.move(str(item), str(target))
            try:
                parked.rmdir()
            except OSError:
                pass
            log(state, "已重新启用机器人相关插件")
    else:
        parked.mkdir(parents=True, exist_ok=True)
        moved = 0
        for name in BOT_PLUGINS:
            src = plugins / name
            if src.exists():
                shutil.move(str(src), str(parked / name))
                moved += 1
        if moved:
            log(state, f"已停用 {moved} 个机器人插件（仅换肤模式）")


def set_mode(state: dict, paths: dict, mode: str) -> None:
    if mode not in MODES:
        raise RuntimeError(f"未知模式：{mode}")
    csgo = paths["csgo"]
    if not csgo:
        raise RuntimeError("没有找到 CS2 目录")
    kind = MODES[mode]["gameinfo"]
    ledger = Ledger(csgo)
    text = gameinfo_text(kind, csgo)
    ledger.put_bytes(csgo / "gameinfo.gi", text.encode("utf-8"))
    ledger.save()
    if mode == "skin":
        set_plugins_enabled(state, paths, False)
    elif mode == "boost":
        # 免插件模式：插件文件原样留在盘上（不删不移），只是不挂载 → 永远不会被加载
        pass
    else:
        set_plugins_enabled(state, paths, True)
    if mode in ("offline", "boost"):
        guard = state.setdefault("guard", {})
        if guard.get("suspended"):
            guard["suspended"] = False
            guard["note"] = ""
    state["mode"] = mode
    log(state, f"已切换模式：{MODES[mode]['label']}")


def set_difficulty(state: dict, paths: dict, level: str) -> None:
    if level not in ("Low", "Medium", "High"):
        raise RuntimeError("难度只能是 Low / Medium / High")
    csgo = paths["csgo"]
    src = csgo / "overrides" / level / "botprofile.vpk"
    if not src.exists():
        src = PKG_BOT / "overrides" / level / "botprofile.vpk"
    if not src.exists():
        raise RuntimeError(f"缺少难度文件：overrides/{level}/botprofile.vpk")
    ledger = Ledger(csgo)
    ledger.put(src, csgo / "overrides" / "botprofile.vpk")
    ledger.save()
    state["difficulty"] = level
    log(state, f"人机难度 → {DIFFICULTY_LABEL[level]}")


# --------------------------------------------------------------------------
# 配置生成
# --------------------------------------------------------------------------

def cfg_body(state: dict, include_plugin_cmds: bool = True) -> str:
    m = state["match"]
    inv = state["invsim"]
    lines = [
        "// ============================================================",
        "//  CS2 WORKBENCH 自动生成，请勿手动修改",
        "//  改完设置回到工作台点「写入配置」即可覆盖本文件",
        "// ============================================================",
        "",
        "// ---- 服务器 ----",
        f'hostname "{m.get("hostname", "CS2 WORKBENCH")}"',
        "// sv_lan 必须是 0：写成 1 就是「LAN 模式」（无心跳、无 Steam 认证），",
        "// 引擎不会向 Steam 注册这台服务器，控制台也就不打印",
        "// [Server] SV:  ServerSteamID=[A:1:...] (数字)，好友拿不到地址自然连不进来。",
        "// 默认值本来就是 0，这里显式写一次，防止被别的 cfg / 旧配置带成 1。",
        "sv_lan 0",
        f"sv_cheats {1 if m.get('cheats', True) else 0}",
        "",
        "// ---- 好友联机提示（只是控制台文字，不影响任何 cvar）----",
        'echo "[CS2 Workbench] 好友联机：向上翻到 [Server] SV: ServerSteamID=[A:1:...] (数字)"',
        'echo "[CS2 Workbench] 把那串原样发给好友，他输入 connect [A:1:...] (数字) 即可进来"',
        "",
        "// ---- 回合规则 ----",
        "mp_autoteambalance 0",
        "mp_limitteams 0",
        "mp_autokick 0",
        f"mp_friendlyfire {1 if m.get('friendlyFire') else 0}",
        f"mp_roundtime {m.get('roundTime', 1.92)}",
        f"mp_roundtime_defuse {m.get('roundTime', 1.92)}",
        f"mp_freezetime {m.get('freezeTime', 3)}",
        f"mp_startmoney {m.get('startMoney', 800)}",
        "mp_maxmoney 16000",
        f"mp_c4timer {m.get('c4timer', 40)}",
        f"mp_warmuptime {m.get('warmupTime', 0)}",
        "mp_warmup_pausetimer 1",
        "mp_do_warmup_period 0",
        "",
        "// ---- 人机 ----",
        f"bot_quota {m.get('botQuota', 10)}",
        "bot_quota_mode normal",
        "// bot_difficulty 由上面的「预设内联」块写入（5 + 按 bot 单独算），这里不覆盖",
        "sv_auto_adjust_bot_difficulty 0",
        "sv_compute_per_bot_difficulty 1",
        "bot_autodifficulty_threshold_high 20.0",
        "bot_autodifficulty_threshold_low -20.0",
        "bot_stop 0",
        "bot_dont_shoot 0",
        f"bot_allow_grenades {1 if m.get('botGrenades') else 0}",
        f"bot_eco_limit {m.get('ecoLimit', 2800)}",
        "bot_defer_to_human_goals 0",
        "bot_defer_to_human_items 0",
        "// 机器人买什么（与 CS2BotImprover/cfg 里的预设保持一致）",
        f'bot_loadout {BOT_LOADOUTS.get(str(m.get("loadout") or "random"), BOT_LOADOUTS["random"])["line"]}',
        "",
        "// ---- 机器人 AI（BotAimImprover / NadeSystem 读取）----",
        f"bot_aim {state.get('aim', 'mixed')}",
        f"bot_nades {state.get('nades', 'normal')}",
        "",
        "// ---- Inventory Simulator（换肤）----",
    ]
    if state.get("skinSource") == "site":
        lines += [
            f"// 直接连官网 {SITE_URL}，按当前 Steam 账号读取已保存的库存",
            '// 在网站上改完皮肤，"!ws" 即可刷新',
            f'invsim_url "{SITE_URL}"',
        ]
    else:
        lines += [
            "// 使用工作台本地库存（离线可用），游戏内 !ws 立即生效",
            f'invsim_url "http://127.0.0.1:{RUNTIME_PORT}"',
        ]
    lines += [
        'invsim_file ""',
        f"invsim_ws_enabled {1 if inv.get('ws', True) else 0}",
        f"invsim_ws_immediately {1 if inv.get('immediately', True) else 0}",
        f"invsim_loadout_enabled {1 if inv.get('loadout', True) else 0}",
        f"invsim_fallback_team {1 if inv.get('fallbackTeam', True) else 0}",
        f"invsim_spray_enabled {1 if inv.get('spray', False) else 0}",
        f"invsim_stattrak_ignore_bots {1 if inv.get('stattrakIgnoreBots', False) else 0}",
        "invsim_persist_inventory 1",
        "invsim_require_inventory 0",
        "",
    ]
    if state.get("mode") == "boost":
        # 免插件模式：插件专属 cvar 一条都不写，否则控制台满屏 Unknown command
        kept: list[str] = []
        skipping = False
        for line in lines:
            if line.startswith("// ---- Inventory Simulator") or "BotAimImprover" in line or "机器人买什么" in line:
                skipping = True
                continue
            if skipping:
                continue
            if line.startswith(("bot_loadout", "bot_aim", "bot_nades")):
                continue
            kept.append(line)
        kept += [
            "// 免插件强化模式：机器人强度由 overrides/botprofile.vpk 决定",
            "// （botprofile.db + scripts/ai 行为树，引擎直接读取，不需要插件）",
            "",
        ]
        lines = kept
    return "\n".join(lines)


def preset_inline_lines(state: dict, preset: str) -> list[str]:
    """读模组预设 cfg 的原文，用于内联兜底。

    为什么需要内联：`exec my_bot_normal_config` 只有在引擎能解析到文件、且这行没被
    任何字符污染时才会执行。曾经把它写成 `exec xxx  // 中文注释` 的同一行，
    CS2 把整行当注释丢掉，结果 bot_difficulty / custom_bot_difficulty 全都没生效，
    进游戏就是原版人机。现在：exec 单独一行 + 预设内容直接内联，两层保证。
    """
    name = BOT_PRESETS[preset]["file"]
    for base in (bot_cfg_dir(state), PKG_BOT / "cfg"):
        if not base:
            continue
        path = base / name
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").split("\n")]
        return [ln for ln in lines if ln.strip() and not ln.lstrip().startswith("//")]
    return []


def preset_block(state: dict, preset: str) -> list[str]:
    """内联预设（放在工作台自己的设置之前，这样界面上的选择仍然后压生效）。"""
    if state.get("mode") == "boost":
        return []
    lines = preset_inline_lines(state, preset)
    if not lines:
        return []
    name = BOT_PRESETS[preset]["file"]
    return ["", f"// ---- 机器人预设内联（{name}）：即使 exec 没跑，这些 cvar 也一定生效 ----", *lines, ""]


def match_cfg_text(state: dict) -> str:
    body = cfg_body(state)
    mode = state["match"]["gamemode"]
    preset = active_preset(state)
    head = ["// 启动时执行", ""]
    if mode in GAMEMODES and GAMEMODES[mode]["cfg"]:
        head.append(f"exec {GAMEMODES[mode]['cfg']}")
    if state.get("mode") != "boost":
        # 注释必须单独一行：exec 后面跟 // 会让整行被当成注释
        head.append(f"exec {BOT_PRESETS[preset]['file'][:-4]}")
        head.append(f"// 机器人预设：{BOT_PRESETS[preset]['label']}")
    head.append("")
    parts = ["\n".join(head).rstrip("\n"), "\n".join(preset_block(state, preset)).strip("\n"), body]
    return "\n\n".join(p for p in parts if p) + "\n"


def server_cfg_text(state: dict) -> str:
    mode = state["match"]["gamemode"]
    preset = active_preset(state)
    head = [
        "// 每次加载地图后执行（覆盖 gamemode_*.cfg 中的默认值）",
        "",
    ]
    if mode in GAMEMODES and GAMEMODES[mode]["cfg"]:
        head.append(f"exec {GAMEMODES[mode]['cfg']}")
    if state.get("mode") != "boost":
        head.append(f"exec {BOT_PRESETS[preset]['file'][:-4]}")
        head.append(f"// CS2BotImprover 预设：{BOT_PRESETS[preset]['label']}")
    head.append("")
    parts = ["\n".join(head).rstrip("\n"), "\n".join(preset_block(state, preset)).strip("\n"), cfg_body(state)]
    return "\n\n".join(p for p in parts if p) + "\n"


def sanitize_invsim(csgo: Path, state: dict) -> None:
    """插件加载时会读取 invsim_file；客户端此时全局变量尚未初始化，
    若该文件存在会导致 InventorySimulator 加载失败。库存改由本地接口提供，
    所以这里确保默认路径下没有这个文件。"""
    legacy = csgo / "addons" / "counterstrikesharp" / "configs" / "plugins" / "InventorySimulator" / "inventories.json"
    if legacy.exists():
        try:
            legacy.unlink()
            log(state, "已移除遗留的 inventories.json（改用本地接口提供库存）")
        except OSError:
            pass


def write_cfgs(state: dict, paths: dict) -> dict:
    csgo = paths["csgo"]
    if not csgo:
        raise RuntimeError("没有找到 CS2 目录")
    sanitize_invsim(csgo, state)
    cfg_dir = csgo / "cfg"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    mode = state["match"]["gamemode"]

    files = {}
    files["wb_match.cfg"] = match_cfg_text(state)
    files[f"gamemode_{mode}_server.cfg"] = server_cfg_text(state)
    files["wb_inmatch.cfg"] = "\n".join([
        "// 进入地图后可在控制台 exec wb_inmatch 应用机器人 AI 设置",
        f"bot_aim {state.get('aim', 'mixed')}",
        f"bot_nades {state.get('nades', 'normal')}",
        "",
    ])
    ledger = Ledger(csgo)
    for name, text in files.items():
        ledger.put_text(cfg_dir / name, text)
    ledger.save()
    log(state, f"已写入配置：wb_match.cfg / gamemode_{mode}_server.cfg")
    # 顺手把插件自己的预设 cfg 也改成一致的（两边都写，避免下次部署把它覆盖回旧值）
    try:
        sync = sync_bot_cfg(state, paths)
        if sync.get("ok"):
            files[BOT_PRESETS[active_preset(state)]["file"]] = "（原地更新，不是整体覆盖）"
    except Exception as exc:  # noqa: BLE001
        log(state, f"同步插件预设失败：{exc}", "error")
    return {"files": sorted(files)}


# --------------------------------------------------------------------------
# 与 CS2BotImprover 插件自己的 cfg 同步
# 插件真正的机器人强度来自它自己的 my_bot_*_config.cfg（Panel.exe 改的也是它），
# 工作台只负责把界面上那几项「翻译」成 cvar 写回去，其余行一个都不动。
# --------------------------------------------------------------------------

BOT_PRESETS = {
    "normal": {"label": "常规强化", "file": "my_bot_normal_config.cfg",
               "desc": "默认的强化 AI：高视野、无拉枪延迟、单点爆头"},
    "ffa": {"label": "自由混战", "file": "my_bot_ffa_config.cfg",
            "desc": "个人死斗式 bot，随机买枪、见人就冲"},
    "rush": {"label": "冲锋 Rush", "file": "my_bot_rush_config.cfg",
             "desc": "Rush 行为树，bot 会整队冲点"},
}

BOT_LOADOUTS = {
    "random": {"label": "随机购买", "line": '""'},
    "armor": {"label": "全甲", "line": "vesthelm defuser"},
    "rifle": {"label": "全甲步枪", "line": "ak47 vesthelm defuser"},
    "sniper": {"label": "全甲狙击", "line": "awp vesthelm defuser"},
    "pistol": {"label": "全甲手枪", "line": "p250 vesthelm defuser"},
}

# 工作台接管的 cvar（其余全部原样保留）
MANAGED_CVARS = (
    "sv_cheats", "mp_friendlyfire", "mp_roundtime", "mp_roundtime_defuse",
    "mp_freezetime", "mp_startmoney", "mp_c4timer", "bot_quota",
    "bot_allow_grenades", "bot_eco_limit", "bot_loadout", "bot_aim", "bot_nades",
)


def active_preset(state: dict) -> str:
    preset = str(state.get("match", {}).get("preset") or "normal")
    return preset if preset in BOT_PRESETS else "normal"


def bot_cfg_dir(state: dict) -> Path | None:
    bd = bot_improver_dir(state)
    if bd and (bd / "cfg").is_dir():
        return bd / "cfg"
    if (PKG_BOT / "cfg").is_dir():
        return PKG_BOT / "cfg"
    return None


def bot_cfg_paths(state: dict, paths: dict, preset: str | None = None) -> tuple[Path | None, Path | None]:
    """(模组目录里的那份, 游戏 cfg 里的那份)"""
    name = BOT_PRESETS[preset or active_preset(state)]["file"]
    mod_dir = bot_cfg_dir(state)
    csgo = paths.get("csgo")
    return (mod_dir / name if mod_dir else None,
            csgo / "cfg" / name if csgo else None)


def managed_cvars(state: dict) -> dict:
    """把界面上那几项翻译成插件认识的行。"""
    m = state.get("match", {})
    loadout = BOT_LOADOUTS.get(str(m.get("loadout") or "random"), BOT_LOADOUTS["random"])
    return {
        "sv_cheats": "1" if m.get("cheats", True) else "0",
        "mp_friendlyfire": "1" if m.get("friendlyFire") else "0",
        "mp_roundtime": str(m.get("roundTime", 1.92)),
        "mp_roundtime_defuse": str(m.get("roundTime", 1.92)),
        "mp_freezetime": str(m.get("freezeTime", 3)),
        "mp_startmoney": str(m.get("startMoney", 800)),
        "mp_c4timer": str(m.get("c4timer", 40)),
        "bot_quota": str(m.get("botQuota", 10)),
        "bot_allow_grenades": "1" if m.get("botGrenades") else "0",
        "bot_eco_limit": str(m.get("ecoLimit", 2800)),
        "bot_loadout": loadout["line"],
        "bot_aim": str(state.get("aim", "mixed")),
        "bot_nades": str(state.get("nades", "normal")),
    }


def set_cvar(text: str, key: str, value: str) -> str:
    """原地替换一行 cvar；文件里没有就追加。注释与其它行原样保留。"""
    pattern = re.compile(rf"^([ \t]*){re.escape(key)}([ \t]+)(.*)$", re.I | re.M)

    def _sub(match: re.Match) -> str:
        return f"{match.group(1)}{key} {value}"

    if pattern.search(text):
        return pattern.sub(_sub, text)
    tail = "" if text.endswith("\n") or not text else "\n"
    return f"{text}{tail}{key} {value}\n"


def _read_cfg(path: Path) -> tuple[str, str]:
    """读 cfg 并记住它的换行风格，写回时原样还原（免得整个文件看起来都被改了）。"""
    raw = path.read_bytes()
    text = raw.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")
    return text, ("\r\n" if b"\r\n" in raw else "\n")


def _backup_cfg_once(path: Path) -> None:
    """第一次改动模组原文件前留一份，后悔了能换回去。"""
    target = HOME_DIR / "botcfg-backup" / path.name
    if target.exists():
        return
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    except OSError:
        pass


def read_bot_cfg(state: dict, paths: dict, preset: str | None = None) -> dict:
    """读当前预设文件里的实际值（游戏里的那份优先）。"""
    mod_path, game_path = bot_cfg_paths(state, paths, preset)
    text = ""
    source = ""
    for candidate in (game_path, mod_path, (PKG_BOT / "cfg" / BOT_PRESETS[preset or active_preset(state)]["file"])):
        if candidate and candidate.exists():
            text = read_text(candidate)
            if text:
                source = str(candidate)
                break
    values: dict[str, str] = {}
    for key in MANAGED_CVARS:
        match = re.search(rf"^[ \t]*{re.escape(key)}[ \t]+(.*)$", text, re.I | re.M)
        if match:
            values[key] = match.group(1).strip()
    return {"values": values, "source": source, "exists": bool(text)}


def sync_bot_cfg(state: dict, paths: dict, preset: str | None = None) -> dict:
    """把界面设置写回插件 cfg：模组目录 + 游戏 cfg 两份保持一致。"""
    preset = preset or active_preset(state)
    mod_path, game_path = bot_cfg_paths(state, paths, preset)
    fallback = PKG_BOT / "cfg" / BOT_PRESETS[preset]["file"]
    base = ""
    newline = "\n"
    for candidate in (game_path, mod_path, fallback):
        if candidate and candidate.exists():
            base, newline = _read_cfg(candidate)
            if base.strip():
                break
    if not base.strip():
        return {"ok": False, "error": f"找不到预设文件：{BOT_PRESETS[preset]['file']}", "files": []}

    text = base
    for key, value in managed_cvars(state).items():
        text = set_cvar(text, key, value)

    written: list[str] = []
    if mod_path and mod_path.parent.is_dir():
        try:
            current = mod_path.read_bytes().decode("utf-8", "replace") if mod_path.exists() else ""
            if current.replace("\r\n", "\n") != text:
                if mod_path.exists():
                    _backup_cfg_once(mod_path)
                mod_path.write_bytes(text.replace("\n", newline).encode("utf-8"))
                written.append(str(mod_path))
        except OSError as exc:
            log(state, f"写入模组配置失败：{exc}", "error")
    if game_path and paths.get("csgo"):
        try:
            unchanged = game_path.exists() and read_text(game_path).strip() == text.strip()
        except OSError:
            unchanged = False
        if not unchanged:
            ledger = Ledger(paths["csgo"])
            ledger.put_text(game_path, text, newline=newline)
            ledger.save()
            written.append(str(game_path))
    state["botSync"] = {"at": time.strftime("%H:%M:%S"), "preset": preset,
                        "files": written, "newline": "CRLF" if newline == "\r\n" else "LF"}
    return {"ok": True, "preset": preset, "files": written,
            "values": managed_cvars(state)}


def hydrate_from_bot_cfg(state: dict, paths: dict) -> dict:
    """开机时把插件 cfg 里的真实值读回 state，界面显示的就是游戏里生效的。"""
    data = read_bot_cfg(state, paths)
    values = data["values"]
    if not values:
        return state
    m = state.setdefault("match", {})
    mapping = {
        "mp_roundtime": ("roundTime", float), "mp_roundtime_defuse": ("roundTime", float),
        "mp_freezetime": ("freezeTime", int), "mp_startmoney": ("startMoney", int),
        "mp_c4timer": ("c4timer", int), "bot_quota": ("botQuota", int),
        "bot_eco_limit": ("ecoLimit", int),
    }
    for key, (field, cast) in mapping.items():
        raw = values.get(key)
        if not raw:
            continue
        try:
            m[field] = cast(float(raw))
        except (TypeError, ValueError):
            continue
    if "mp_friendlyfire" in values:
        m["friendlyFire"] = values["mp_friendlyfire"].startswith("1")
    if "bot_allow_grenades" in values:
        m["botGrenades"] = values["bot_allow_grenades"].startswith("1")
    if "sv_cheats" in values:
        m["cheats"] = values["sv_cheats"].startswith("1")
    line = values.get("bot_loadout")
    if line is not None:
        for key, item in BOT_LOADOUTS.items():
            if item["line"].strip('"') == line.strip('"'):
                m["loadout"] = key
                break
    if values.get("bot_aim") in ("head", "mixed", "body"):
        state["aim"] = values["bot_aim"]
    if values.get("bot_nades") in ("off", "less", "normal", "more", "max"):
        state["nades"] = values["bot_nades"]
    return state


# --------------------------------------------------------------------------
# 自检 / 自愈：每次开机、每次启动游戏前都过一遍
# 换肤和强化人机依赖的是「gameinfo 挂载 + addons 文件 + 插件目录 + 难度 vpk」，
# 任何一样被 CS2 校验、模组 Panel、或误操作改回去，这里都会重新补齐。
# --------------------------------------------------------------------------

def _ensure_gameinfo(state: dict, paths: dict, ledger: Ledger, fixed: list, missing: list) -> None:
    csgo = paths["csgo"]
    kind = MODES.get(state.get("mode", "offline"), MODES["offline"])["gameinfo"]
    if kind == "boost":
        # 免插件强化：必须是「有 overrides 覆盖、无 metamod」，且不受隔离状态影响
        target = csgo / "gameinfo.gi"
        text = read_text(target)
        if "csgo/addons/metamod" in text or "csgo/overrides/botprofile.vpk" not in text:
            try:
                ledger.put_bytes(target, gameinfo_text("boost", csgo).encode("utf-8"))
                fixed.append("gameinfo 切到免插件强化挂载")
            except Exception as exc:  # noqa: BLE001
                missing.append(f"gameinfo 模板（{exc}）")
        return
    if (state.get("guard") or {}).get("suspended"):
        # 隔离状态：用户/守护主动摘掉了模组挂载，自检不要再装回去
        return
    target = csgo / "gameinfo.gi"
    text = read_text(target)
    has_meta = "csgo/addons/metamod" in text
    if kind in ("withbots", "skin"):
        need = not has_meta or (kind == "withbots" and "csgo/overrides/botprofile.vpk" not in text)
        # 位置也要对：挂在 `Game csgo` 后面时引擎先加载官方 server.dll，
        # Metamod 的 loader 遮蔽不上，插件一个都不加载（换肤 / 强化 AI 全失效）
        misplaced = has_meta and not gameinfo_mount_order_ok(text)
        if need or misplaced:
            try:
                ledger.put_bytes(target, gameinfo_text(kind, csgo).encode("utf-8"))
                fixed.append("gameinfo 恢复模组挂载" if need else "gameinfo 挂载位置修正（Metamod 才能加载）")
            except Exception as exc:  # noqa: BLE001
                missing.append(f"gameinfo 模板（{exc}）")
    elif kind == "online" and has_meta:
        # 在线原版：不主动改，交给「恢复正常在线模式」按钮
        pass


def _ensure_addons(state: dict, paths: dict, ledger: Ledger, fixed: list, missing: list) -> None:
    csgo = paths["csgo"]
    addons = csgo / "addons"
    if not (addons / "metamod" / "bin").is_dir() and (PKG_BOT / "addons" / "metamod").is_dir():
        ledger.copy_tree(PKG_BOT / "addons" / "metamod", addons / "metamod")
        fixed.append("重新部署 Metamod")
    for vdf in ("metamod.vdf", "metamod_x64.vdf"):
        src = PKG_BOT / "addons" / vdf
        if src.exists() and not (addons / vdf).exists():
            ledger.put(src, addons / vdf)
            fixed.append(f"补齐 {vdf}")
    cssharp = addons / "counterstrikesharp"
    if not (cssharp / "bin").is_dir():
        core = PKG_BOT / "addons" / "counterstrikesharp"
        if core.is_dir():
            ledger.copy_tree(core, cssharp)
            fixed.append("重新部署 CounterStrikeSharp 核心")
        else:
            missing.append("CounterStrikeSharp 核心")


def _ensure_plugins(state: dict, paths: dict, ledger: Ledger, fixed: list, missing: list) -> None:
    cssharp = paths["csgo"] / "addons" / "counterstrikesharp"
    plugins = cssharp / "plugins"
    parked = cssharp / "plugins_off"
    plugins.mkdir(parents=True, exist_ok=True)
    # 仅换肤模式刻意停用了机器人插件，别在自检里又搬回来
    wanted = ["InventorySimulator"] if state.get("mode") == "skin" else list(BOT_PLUGINS) + ["InventorySimulator"]
    for name in wanted:
        dst = plugins / name
        if dst.is_dir():
            continue
        off = parked / name
        if off.is_dir():
            try:
                shutil.move(str(off), str(dst))
                fixed.append(f"启用插件 {name}")
                continue
            except OSError:
                pass
        src = PKG_BOT / "addons" / "counterstrikesharp" / "plugins" / name
        if not src.is_dir() and PKG_INV:
            src = PKG_INV / "addons" / "counterstrikesharp" / "plugins" / name
        if src.is_dir():
            ledger.copy_tree(src, dst)
            fixed.append(f"补齐插件 {name}")
        else:
            missing.append(f"插件 {name}")
    if parked.is_dir() and not any(parked.iterdir()):
        try:
            parked.rmdir()
        except OSError:
            pass


def _ensure_bothider(state: dict, paths: dict, ledger: Ledger, fixed: list, missing: list) -> None:
    """BotHider 就位（真人名字 / 头像），旧版顺手升级掉。"""
    csgo = paths.get("csgo")
    if not csgo:
        return
    if state.get("mode") == "skin":
        return  # 仅换肤模式保留原版 bot，不挂身份伪装
    try:
        steps = ensure_bothider(csgo, ledger)
    except Exception as exc:  # noqa: BLE001
        missing.append(f"BotHider: {exc}")
        return
    fixed.extend(steps)
    if not bothider_enabled(csgo):
        missing.append("BotHider（真人名字/头像）")


def _ensure_difficulty(state: dict, paths: dict, ledger: Ledger, fixed: list, missing: list) -> None:
    level = state.get("difficulty", "Medium")
    if state.get("mode") not in ("offline", "boost") or level not in DIFFICULTY_LABEL:
        return
    vpk_dir = paths["csgo"] / "overrides"
    active = vpk_dir / "botprofile.vpk"
    target = vpk_dir / level / "botprofile.vpk"
    if not target.exists() and (PKG_BOT / "overrides" / level / "botprofile.vpk").exists():
        ledger.put(PKG_BOT / "overrides" / level / "botprofile.vpk", target)
        fixed.append(f"补齐难度文件 {level}")
    try:
        if target.exists() and (not active.exists() or sha(active) != sha(target)):
            ledger.put(target, active)
            fixed.append(f"难度档位校准为 {DIFFICULTY_LABEL[level]}")
    except OSError:
        pass


def _ensure_plugins_compat(state: dict, paths: dict, ledger: Ledger, fixed: list, missing: list) -> None:
    """CounterStrikeSharp / Metamod 低于适配版就从包内升级。"""
    csgo = paths["csgo"]
    css = csgo / "addons" / "counterstrikesharp"
    if not css.is_dir():
        return
    installed = installed_cssharp_version(csgo)
    pkg = package_cssharp_version()
    if installed and pkg and ver_tuple(installed) < ver_tuple(MIN_CSS_VERSION) \
            and ver_tuple(pkg) >= ver_tuple(MIN_CSS_VERSION):
        src = PKG_BOT / "addons" / "counterstrikesharp"
        for sub in ("bin", "api", "shared", "lang", "source"):
            folder = src / sub
            if not folder.is_dir():
                continue
            for item in folder.rglob("*"):
                if item.is_file():
                    ledger.put(item, css / item.relative_to(src))
        gd = src / "gamedata" / "gamedata.json"
        if gd.exists():
            ledger.put(gd, css / "gamedata" / "gamedata.json")
        fixed.append(f"CounterStrikeSharp {installed} → {pkg}")
    elif installed and ver_tuple(installed) < ver_tuple(MIN_CSS_VERSION) and not missing:
        missing.append(f"CounterStrikeSharp {installed} 低于适配版 {MIN_CSS_VERSION}")

    meta = csgo / "addons" / "metamod"
    for name in ("counterstrikesharp.vdf", "BotController.vdf", "BotVision.vdf"):
        s = PKG_BOT / "addons" / "metamod" / name
        if s.exists() and not (meta / name).exists():
            ledger.put(s, meta / name)
            fixed.append(name)


def ensure_ready(state: dict, paths: dict, repair: bool = True, quiet: bool = False) -> dict:
    """环境自检（可自动修复）。返回 fixed / missing，界面上直接能看到修了什么。"""
    csgo = paths.get("csgo")
    if not csgo or not csgo.is_dir():
        return {"ok": False, "fixed": [], "missing": ["CS2 目录"], "at": time.strftime("%H:%M:%S")}
    fixed: list[str] = []
    missing: list[str] = []
    ledger = Ledger(csgo)
    # 「在线原版」模式 = 用户要打官匹（可能刚点过「一键删除全部模组文件」）。
    # 这时候只校准 gameinfo，绝不能把 metamod / 插件 / cfg 又装回去。
    online = (state.get("mode") or "") == "online"
    steps = (_ensure_gameinfo,) if online else (
        _ensure_gameinfo, _ensure_addons, _ensure_plugins, _ensure_plugins_compat,
        _ensure_bothider, _ensure_difficulty)
    for step in steps:
        try:
            step(state, paths, ledger, fixed, missing)
        except Exception as exc:  # noqa: BLE001
            missing.append(f"{step.__name__}: {exc}")
    if fixed:
        ledger.save()
    if not online:
        try:
            sync = sync_bot_cfg(state, paths)
            if sync.get("ok") and not (csgo / "cfg" / "wb_match.cfg").exists():
                write_cfgs(state, paths)
        except Exception as exc:  # noqa: BLE001
            missing.append(f"cfg 同步: {exc}")
    result = {"ok": not missing, "fixed": fixed, "missing": missing,
              "at": time.strftime("%H:%M:%S")}
    state["selfCheck"] = result
    if fixed and not quiet:
        log(state, "环境自检已修复：" + "、".join(fixed))
    elif missing and not quiet:
        log(state, "环境自检发现问题：" + "、".join(missing), "error")
    return result


# --------------------------------------------------------------------------
# 库存（换肤）
# --------------------------------------------------------------------------

def item_payload(entry: dict, def_index: int, wear_range: tuple[float, float] | None = None) -> dict | None:
    kit = entry.get("paint")
    if not kit:
        return None
    wear = entry.get("wear")
    wear = 0.0 if wear is None else float(wear)
    if wear_range:
        wear = min(max(wear, wear_range[0]), wear_range[1])
    wear = min(max(wear, 0.0), 1.0)
    payload = {"def": int(def_index), "paint": int(kit), "wear": round(wear, 4)}
    seed = entry.get("seed")
    if seed not in (None, ""):
        payload["seed"] = int(seed)
    stattrak = entry.get("stattrak")
    if stattrak not in (None, ""):
        payload["stattrak"] = int(stattrak)
    nametag = (entry.get("nametag") or "").strip()
    if nametag:
        payload["nametag"] = nametag
    return payload


def build_inventory(state: dict) -> dict:
    model = state.get("inventory", {})
    teams = model.get("2", {}) or {}
    teams_ct = model.get("3", {}) or {}
    payload = {
        "agents": {},
        "collectible": None,
        "ctWeapons": {},
        "gloves": {},
        "graffiti": None,
        "knives": {},
        "loadout": None,
        "musicKit": None,
        "pet": None,
        "tWeapons": {},
    }
    by_team = {"2": teams, "3": teams_ct}
    names = {"2": "tWeapons", "3": "ctWeapons"}
    for team, data in by_team.items():
        knife = data.get("knife") or {}
        if knife.get("def"):
            item = item_payload(knife, knife["def"])
            if item:
                payload["knives"][team] = item
        gloves = data.get("gloves") or {}
        if gloves.get("def"):
            item = item_payload(gloves, gloves["def"])
            if item:
                payload["gloves"][team] = item
        for def_index, entry in (data.get("weapons") or {}).items():
            item = item_payload(entry, int(def_index))
            if item:
                payload[names[team]][str(def_index)] = item
    return payload


def save_inventory(state: dict, paths: dict) -> dict:
    csgo = paths["csgo"]
    if not csgo:
        raise RuntimeError("没有找到 CS2 目录")
    steam_id = (state.get("steamId") or "").strip()
    if not re.fullmatch(r"7656119\d{10}", steam_id):
        raise RuntimeError("SteamID64 不正确（应为 7656119 开头的 17 位数字）")

    inventory = build_inventory(state)
    payload = {steam_id: inventory}

    # 注意：插件的 invsim_file 只在插件加载瞬间读取，而客户端此时全局变量还没初始化，
    # 直接放 inventories.json 会让 InventorySimulator 加载失败。所以默认不放这个文件，
    # 改由本地 HTTP 接口按官方 API 的格式提供库存。
    legacy = csgo / "addons" / "counterstrikesharp" / "configs" / "plugins" / "InventorySimulator" / "inventories.json"
    if legacy.exists():
        try:
            legacy.unlink()
            log(state, "已移除 inventories.json（改由本地接口提供库存）")
        except OSError:
            pass

    export_dir = HOME_DIR / "exports"
    export_dir.mkdir(parents=True, exist_ok=True)
    (export_dir / "inventories.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    (HOME_DIR / "inventory.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    counts = {
        "t": len(inventory["tWeapons"]),
        "ct": len(inventory["ctWeapons"]),
        "knife": len(inventory["knives"]),
        "gloves": len(inventory["gloves"]),
    }
    tail = "游戏内 !ws 立即生效" if state.get("skinSource") != "site" else "（当前皮肤源是官网，本地库存仅作备份）"
    log(state, f"库存已保存（T {counts['t']} / CT {counts['ct']} / 刀 {counts['knife']} / 手套 {counts['gloves']}），{tail}")
    return {"path": str(export_dir / "inventories.json"), "payload": payload, "counts": counts}


# --------------------------------------------------------------------------
# 官网库存（inventory.cstrike.app）
# --------------------------------------------------------------------------

def site_equipped(steam_id: str, timeout: int = 15) -> dict:
    url = f"{SITE_URL}/api/equipped/v5/{steam_id}.json"
    request = urllib.request.Request(url, headers={
        "User-Agent": "CS2Workbench/1.1 (+local)",
        "Accept": "application/json",
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read().decode("utf-8", errors="replace").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"官网返回的不是 JSON：{exc}") from exc
    return data if isinstance(data, dict) else {}


def _clean_number(value):
    if value in (None, "", -1, "-1"):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def model_from_equipped(data: dict) -> dict:
    """把官网 EquippedV5Response 转成工作台的编辑模型。"""
    model = {"2": {"weapons": {}}, "3": {"weapons": {}}}
    for team, key in (("2", "tWeapons"), ("3", "ctWeapons")):
        for def_index, item in (data.get(key) or {}).items():
            if not isinstance(item, dict) or not item.get("paint"):
                continue
            entry = {"paint": int(item["paint"])}
            if item.get("wear") is not None:
                entry["wear"] = round(float(item["wear"]), 4)
            for field in ("seed", "stattrak"):
                value = _clean_number(item.get(field))
                if value is not None:
                    entry[field] = value
            if item.get("nametag"):
                entry["nametag"] = str(item["nametag"])
            model[team]["weapons"][str(def_index)] = entry

        knife = (data.get("knives") or {}).get(team)
        if isinstance(knife, dict) and knife.get("def") and knife.get("paint"):
            entry = {"def": int(knife["def"]), "paint": int(knife["paint"])}
            if knife.get("wear") is not None:
                entry["wear"] = round(float(knife["wear"]), 4)
            if knife.get("nametag"):
                entry["nametag"] = str(knife["nametag"])
            model[team]["knife"] = entry

        gloves = (data.get("gloves") or {}).get(team)
        if isinstance(gloves, dict) and gloves.get("def") and gloves.get("paint"):
            entry = {"def": int(gloves["def"]), "paint": int(gloves["paint"])}
            if gloves.get("wear") is not None:
                entry["wear"] = round(float(gloves["wear"]), 4)
            model[team]["gloves"] = entry
    return model


def inventory_counts(model: dict) -> dict:
    return {
        "t": len((model.get("2") or {}).get("weapons") or {}),
        "ct": len((model.get("3") or {}).get("weapons") or {}),
        "knife": sum(1 for t in ("2", "3") if (model.get(t) or {}).get("knife")),
        "gloves": sum(1 for t in ("2", "3") if (model.get(t) or {}).get("gloves")),
    }


def pull_site_inventory(state: dict, steam_id: str) -> dict:
    if not re.fullmatch(r"7656119\d{10}", steam_id or ""):
        raise RuntimeError("SteamID64 不正确（7656119 开头的 17 位数字）")
    try:
        data = site_equipped(steam_id)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"连接 inventory.cstrike.app 失败：{exc}") from exc

    model = model_from_equipped(data)
    counts = inventory_counts(model)
    total = counts["t"] + counts["ct"] + counts["knife"] + counts["gloves"]
    if not total:
        raise RuntimeError("这个账号在 inventory.cstrike.app 上没有已保存的库存（先在网站上配好并保存）")

    state["inventory"] = model
    state["siteCache"] = {
        "at": time.strftime("%H:%M:%S"),
        "steamId": steam_id,
        "counts": counts,
    }
    extras = {
        "agents": len(data.get("agents") or {}),
        "collectible": 1 if data.get("collectible") else 0,
        "musicKit": 1 if data.get("musicKit") else 0,
        "stickers": sum(len(item.get("stickers") or []) for key in ("tWeapons", "ctWeapons")
                        for item in (data.get(key) or {}).values() if isinstance(item, dict)),
    }
    log(state, f"已从官网拉取库存：T {counts['t']} / CT {counts['ct']} / 刀 {counts['knife']} / 手套 {counts['gloves']}")
    return {"inventory": model, "counts": counts, "extras": extras, "steamId": steam_id}


# --------------------------------------------------------------------------
# 启动
# --------------------------------------------------------------------------

def build_launch_args(state: dict, paths: dict) -> list[str]:
    m = state["match"]
    suspended = bool((state.get("guard") or {}).get("suspended")) and state.get("mode") != "boost"
    args = ["-insecure", "-console", "-novid"]
    if not suspended:
        # 隔离模式（模组已挂起）下不 exec 模组 cfg，免得满屏 unknown command；
        # 免插件强化模式要 exec，bot_quota / bot_allow_grenades 这些是官方 cvar
        args += ["+exec", "wb_match.cfg"]
    if m.get("gamemode") in GAMEMODES:
        mode = GAMEMODES[m["gamemode"]]
        args += ["+game_type", str(mode["gt"]), "+game_mode", str(mode["gm"])]
    if m.get("autoMap") and m.get("map"):
        args += ["+map", m["map"]]
    extra = (m.get("extraArgs") or "").strip()
    if extra:
        args += extra.split()
    return args


def launch(state: dict, paths: dict, use_steam: bool = True) -> dict:
    if state.get("mode") == "online":
        raise RuntimeError("当前是「在线原版」模式，请先切到「强化人机（免插件）」或「离线全功能」")
    guard = state.setdefault("guard", {})
    auto_boost = False
    report = compat_report(state, paths)
    if guard.get("suspended") and report.get("adapted"):
        # 插件已升级到适配版，之前的隔离状态不再需要
        guard["suspended"] = False
        guard["broken"] = False
        guard["note"] = ""
        log(state, "检测到 CounterStrikeSharp 已升级到适配版，已自动解除模组隔离")
    if state.get("mode") == "offline":
        # 只有插件版本确实低于适配要求时才降级；适配版（>= 1.0.381）直接跑完整模组
        if report.get("status") == "broken" and not report.get("adapted"):
            set_mode(state, paths, "boost")
            auto_boost = True
            log(state, "完整模组与当前 CS2 不兼容，已自动切到「强化人机（免插件）」，"
                       "机器人手感仍按所选难度覆盖生效", "error")
    if guard.get("suspended") and state.get("mode") != "boost":
        # 老版本工作台留下的隔离状态：隔离现在等于「免插件强化」，
        # 直接把模式对齐，别再用「原版」口径启动（那样 bot 名字会变回机器人）。
        state["mode"] = "boost"
        log(state, "上次崩溃后模组处于隔离状态 → 本次按「免插件强化」启动")
    # 开局前先自检：gameinfo 挂载、插件目录、难度 vpk 有问题就先补好，
    # 免得点了「启动」进游戏却是原版 bot + 没皮肤
    check = ensure_ready(state, paths, repair=True, quiet=True)
    if check.get("missing") and state.get("mode") != "boost":
        raise RuntimeError("环境不完整：" + "、".join(check["missing"]) + "；请先点「安装 / 更新模组」")
    if state.get("mode") != "online":
        write_cfgs(state, paths)
    if state["mode"] in ("offline", "boost") and state.get("difficulty"):
        vpk = paths["csgo"] / "overrides" / "botprofile.vpk"
        level = paths["csgo"] / "overrides" / state["difficulty"] / "botprofile.vpk"
        if level.exists() and (not vpk.exists() or sha(vpk) != sha(level)):
            set_difficulty(state, paths, state["difficulty"])

    args = build_launch_args(state, paths)
    result = _spawn_game(paths, args, use_steam)
    result["autoBoost"] = auto_boost
    log(state, "已启动 CS2：" + " ".join(args))
    start_guard_watch(state)
    return result


def _spawn_game(paths: dict, args: list[str], use_steam: bool = True) -> dict:
    if use_steam and paths.get("steamExe"):
        cmd = [str(paths["steamExe"]), "-applaunch", "730"] + args
        cwd = str(paths["steamExe"].parent)
    else:
        cmd = [str(paths["exe"])] + args
        cwd = str(paths["exe"].parent)
    subprocess.Popen(cmd, cwd=cwd, close_fds=True)
    return {"command": cmd}


# --------------------------------------------------------------------------
# 版本兼容性：游戏版本 vs 模组构建时间
# --------------------------------------------------------------------------

APP_VERSION = "3.1.1"

# CS2 1.42.0.1（2026-11-30 更新，build 27045800）之后：
#   · 换肤 / 强化插件要 CounterStrikeSharp 1.0.381+，低版本会崩在 tier0.dll+0xbc62c；
#   · Metamod 要 2.0.0.1494+，旧 build 钩不住新版 server.dll / engine2.dll；
#   · BotHider 要 0.7.2+，0.7.1 会在进图 20 秒左右崩在 tier0.dll+0xbc62c
#     （换肤与强化人机其实是同一个崩溃连带的受害者）。
MIN_CSS_VERSION = "1.0.381"
MIN_MM_VERSION = "2.0.0.1494"


def ver_tuple(text: str) -> tuple:
    """把 1.0.381 这类版本号变成可比较的元组。"""
    parts = []
    for chunk in str(text or "").split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts or [0])

_MONTHS = {m: i + 1 for i, m in enumerate(
    ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"))}


def _parse_version_date(text: str) -> str:
    """把 'Nov 23 2026' 之类转成 2026-11-23，失败返回空串。"""
    parts = (text or "").replace(",", " ").split()
    if len(parts) >= 3 and parts[0] in _MONTHS:
        try:
            return f"{int(parts[2]):04d}-{_MONTHS[parts[0]]:02d}-{int(parts[1]):02d}"
        except ValueError:
            return ""
    return ""


def _read_kv(path: Path) -> dict:
    data: dict[str, str] = {}
    try:
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            # VDF（appmanifest_730.acf）是 "键"  "值"，steam.inf 是 键=值
            vdf = re.match(r'\s*"([^"]+)"\s+"([^"]*)"', line)
            if vdf:
                data[vdf.group(1)] = vdf.group(2)
                continue
            if "=" in line and not line.strip().startswith("//"):
                key, value = line.split("=", 1)
                data[key.strip()] = value.strip()
    except OSError:
        pass
    return data


def game_build(paths: dict) -> dict:
    csgo = paths.get("csgo")
    if not csgo:
        return {"version": "", "patch": "", "date": "", "build": "", "label": "未找到 CS2"}
    inf = _read_kv(csgo / "steam.inf")
    patch = inf.get("PatchVersion", "")
    date = _parse_version_date(inf.get("VersionDate", ""))
    build_id = ""
    try:
        manifest = csgo.parents[3] / "appmanifest_730.acf"
        build_id = _read_kv(manifest).get("buildid", "")
    except Exception:
        build_id = ""
    label = patch or inf.get("ClientVersion", "") or "未知版本"
    return {"version": label, "patch": patch, "date": date, "build": build_id,
            "label": f"{label}" + (f"（{date}）" if date else "")}


def _file_version(path: Path) -> str:
    if os.name != "nt":
        return ""
    try:
        import ctypes
        from ctypes import wintypes

        size = ctypes.windll.version.GetFileVersionInfoSizeW(str(path), None)
        if not size:
            return ""
        buf = ctypes.create_string_buffer(size)
        if not ctypes.windll.version.GetFileVersionInfoW(str(path), 0, size, buf):
            return ""
        ptr = ctypes.c_void_p()
        length = wintypes.UINT()
        if not ctypes.windll.version.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)):
            return ""

        class Fixed(ctypes.Structure):
            _fields_ = [("sig", wintypes.DWORD), ("struc", wintypes.DWORD),
                        ("ms", wintypes.DWORD), ("ls", wintypes.DWORD),
                        ("pms", wintypes.DWORD), ("pls", wintypes.DWORD),
                        ("mask", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("os", wintypes.DWORD), ("type", wintypes.DWORD),
                        ("sub", wintypes.DWORD), ("dms", wintypes.DWORD), ("dls", wintypes.DWORD)]
        info = ctypes.cast(ptr, ctypes.POINTER(Fixed)).contents
        numeric = f"{info.ms >> 16}.{info.ms & 0xFFFF}.{info.ls >> 16}.{info.ls & 0xFFFF}"
        # 版本字符串（2.0.0-dev+1490 这种）在 StringFileInfo 里，优先用它
        for lang in ("040904b0", "000004b0", "040904e4"):
            sub = "\\StringFileInfo\\" + lang + "\\ProductVersion"
            if not ctypes.windll.version.VerQueryValueW(buf, sub, ctypes.byref(ptr), ctypes.byref(length)):
                continue
            text = ctypes.wstring_at(ctypes.cast(ptr, ctypes.c_void_p).value) or ""
            text = text.strip().strip("\x00")
            if text:
                return text
        return numeric
    except Exception:
        return ""


def installed_metamod_version(csgo: Path | None) -> str:
    if not csgo:
        return ""
    return _file_version(csgo / "addons" / "metamod" / "bin" / "win64" / "metamod.2.cs2.dll")


def package_metamod_version() -> str:
    return _file_version(PKG_BOT / "addons" / "metamod" / "bin" / "win64" / "metamod.2.cs2.dll")


def invsim_version(root: Path | None) -> str:
    """从包目录名 InventorySimulator-v3.8.3 里取版本号。"""
    if not root:
        return ""
    found = re.search(r"v?(\d+\.\d+\.\d+)", root.name)
    return found.group(1) if found else ""


def _sha256(path: Path) -> str:
    try:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return ""


def invsim_state(csgo: Path | None) -> dict:
    """换肤插件是否与包内版本一致：按 DLL 哈希判断，比版本号可靠。"""
    rel = Path("addons") / "counterstrikesharp" / "plugins" / "InventorySimulator" / "InventorySimulator.dll"
    pkg_dll = PKG_INV / rel
    dst_dll = (csgo / rel) if csgo else None
    pkg_hash = _sha256(pkg_dll) if pkg_dll.exists() else ""
    dst_hash = _sha256(dst_dll) if dst_dll and dst_dll.exists() else ""
    return {
        "pkg": invsim_version(PKG_INV),
        "installedHash": dst_hash,
        "present": bool(dst_hash),
        "synced": bool(pkg_hash) and pkg_hash == dst_hash,
        "pkgPresent": bool(pkg_hash),
    }


def gameinfo_mounts(csgo: Path | None) -> dict:
    text = read_text(csgo / "gameinfo.gi") if csgo else ""
    return {
        "exists": bool(text),
        "metamod": "csgo/addons/metamod" in text,
        "botprofile": "csgo/overrides/botprofile.vpk" in text,
        # 位置对不对：写在 `Game csgo` 后面等于没挂（引擎先加载官方 server.dll）
        "orderOk": gameinfo_mount_order_ok(text) if text else False,
    }


def ensure_gameinfo_mounts(csgo: Path, ledger: "Ledger | None" = None,
                           with_botprofile: bool = True) -> list[str]:
    """CS2 每次大更新都会把 gameinfo.gi 换回官方版，这里把挂载点补回去。

    返回补上的条目。没有挂载点 = Metamod 根本不加载 = 换肤和插件强化全部失效；
    有挂载但顺序不对（排在 `Game csgo` 之后）同样等于没挂，所以这里两种都修。
    """
    path = csgo / "gameinfo.gi"
    if not path.exists():
        return []
    try:
        # 必须按字节读：read_text 会把 CRLF 归一成 LF，写回去和 Valve 原件就不是一个哈希了
        text = path.read_bytes().decode("utf-8", "ignore")
    except OSError:
        return []
    wanted = ["csgo/addons/metamod"]
    if with_botprofile:
        wanted.insert(0, "csgo/overrides/botprofile.vpk")
    present = all(item in text for item in wanted)
    if present and gameinfo_mount_order_ok(text):
        return []

    added = [item for item in wanted if item not in text]
    if present:
        # 挂载都在、只是位置错：原地挪到 `Game csgo` 前面，其余字节不动
        new_text = gameinfo_reorder_mounts(text, wanted)
        added = ["挂载顺序修正"] if new_text != text else []
    else:
        new_text = text
        for item in wanted:
            if item in new_text:
                continue
            patched = gameinfo_add_item(new_text, item)
            if patched != new_text:
                new_text = patched
                added.append(item)
    if not added:
        return []
    # 按字节写回：这个文件会被 VAC 校验哈希，换行风格不能变（\r\n → \n 也会失配）
    if ledger is not None:
        ledger.put_bytes(path, new_text.encode("utf-8"))
    else:
        path.write_bytes(new_text.encode("utf-8"))
    return added


def mod_build() -> dict:
    newest = 0.0
    try:
        for item in (PKG_BOT / "addons").rglob("*.dll"):
            try:
                newest = max(newest, item.stat().st_mtime)
            except OSError:
                pass
    except OSError:
        pass
    date = time.strftime("%Y-%m-%d", time.localtime(newest)) if newest else ""
    return {
        "date": date,
        "cssharp": package_cssharp_version(),
        "metamod": _file_version(PKG_BOT / "addons" / "metamod" / "bin" / "win64" / "metamod.2.cs2.dll"),
        "dir": str(PKG_BOT),
    }


def compat_report(state: dict, paths: dict) -> dict:
    """游戏版本 / 模组构建时间 / 插件运行时，三合一的兼容性结论。"""
    game = game_build(paths)
    mod = mod_build()
    guard = state.get("guard") or {}
    csgo = paths.get("csgo")
    installed = installed_cssharp_version(csgo) if csgo else ""
    metamod = installed_metamod_version(csgo)
    pkg_css = package_cssharp_version()
    pkg_metamod = package_metamod_version()
    inv = invsim_state(csgo)
    mounts = gameinfo_mounts(csgo)
    adapted = bool(installed) and ver_tuple(installed) >= ver_tuple(MIN_CSS_VERSION)
    mm_ok = bool(metamod) and ver_tuple(metamod) >= ver_tuple(MIN_MM_VERSION)
    broken = bool(guard.get("broken"))
    stale = bool(game.get("date") and mod.get("date") and game["date"] > mod["date"])
    hider = bothider_enabled(csgo)
    hider_ver = bothider_version(csgo) if csgo else ""

    # 运行时完整性：游戏更新会把 addons 里的 dll 清掉，只留空目录
    core = csgo / "addons" / "counterstrikesharp" if csgo else None
    runtime = {
        "cssExe": bool(core and (core / "bin" / "win64" / "counterstrikesharp.dll").exists()),
        "cssApi": bool(core and (core / "api" / "CounterStrikeSharp.API.dll").exists()),
        "metamodBin": bool(csgo and (csgo / "addons" / "metamod" / "bin" / "win64" / "metamod.2.cs2.dll").exists()),
        "invsim": inv["present"],
    }
    runtime_ok = all(runtime.values())
    missing_parts = [label for label, ok in (
        ("CounterStrikeSharp 主程序", runtime["cssExe"]),
        ("CounterStrikeSharp API", runtime["cssApi"]),
        ("Metamod 二进制", runtime["metamodBin"]),
        ("换肤插件", runtime["invsim"]),
    ) if not ok]

    if not csgo:
        status = "missing"
        title = "没找到 CS2 安装目录"
        detail = "先在「部署」页指定 CS2 的 game/csgo 路径。"
    elif not installed:
        status = "none"
        title = "插件运行时还没安装"
        detail = "点「恢复完整模组」部署一次，换肤与插件级强化就会就位。"
    elif not runtime_ok:
        status = "broken"
        title = "插件运行时不完整"
        detail = (f"CS2 {game.get('label') or '当前版本'} 更新时清掉了部分文件："
                  f"{('、'.join(missing_parts))}。点「更新换肤与插件」一键补齐。")
    elif not mounts["metamod"]:
        status = "broken"
        title = "Metamod 挂载点被游戏更新冲掉了"
        detail = ("gameinfo.gi 里已经没有 csgo/addons/metamod，Metamod 根本不会加载，"
                  "换肤和插件级强化全部失效。点「更新换肤与插件」补回挂载点。")
    elif not mounts.get("orderOk", True):
        status = "broken"
        title = "Metamod 挂载位置不对（插件不会加载）"
        detail = ("两条挂载写在了 `Game csgo` 后面：引擎会先加载官方 server.dll，"
                  "Metamod 遮蔽不上，换肤、强化 AI、真人身份全部不生效。"
                  "点「更新换肤与插件」修正挂载顺序。")
    elif adapted and not mm_ok:
        status = "stale"
        title = f"Metamod 需要升到 {MIN_MM_VERSION}"
        detail = (f"当前 Metamod {metamod or '未知'} 钩不住 CS2 {game.get('version') or ''} 的 server.dll，"
                  f"进图可能闪退或插件不生效。点「更新换肤与插件」升级到 {pkg_metamod or MIN_MM_VERSION}。")
    elif adapted and inv["pkgPresent"] and not inv["synced"]:
        status = "warn"
        title = f"换肤插件可以升到 {inv['pkg'] or '新版'}"
        detail = ("CounterStrikeSharp 已适配，但 InventorySimulator 还是旧版本，"
                  "部分新皮肤/贴纸可能不生效。点「更新换肤与插件」升级。")
    elif adapted:
        status = "ok"
        title = f"已适配 CS2 {game.get('version') or '当前版本'}"
        detail = (f"CounterStrikeSharp {installed} + Metamod {metamod} + "
                  f"换肤 {inv['pkg'] or '?'} + 真人身份 {hider_ver or '未装'} 均已就位，"
                  "换肤、强化 AI 与 bot 的真人名字/头像都正常。")
        if hider_ver and ver_tuple(hider_ver) < ver_tuple(HIDER_MIN_VERSION):
            status = "warn"
            title = f"BotHider 需要升到 {HIDER_MIN_VERSION}"
            detail = (f"当前 BotHider {hider_ver} 在 CS2 {game.get('version') or ''} 上会进图崩溃"
                      f"（tier0.dll+0xbc62c），连带换肤和强化人机一起失效。"
                      f"点「更新换肤与插件」升到 {HIDER_MIN_VERSION} 即可。")
        elif not hider_ver:
            status = "warn"
            title = "真人名字/头像插件还没就位"
            detail = ("BotHider 没装上时 bot 会显示成「机器人 xxx」、头像也是默认图标。"
                      "点「更新换肤与插件」补齐，bot 的名字/头像就会和真人一致。")
    elif broken:
        status = "broken"
        title = "模组与当前 CS2 版本不兼容"
        detail = (f"上次启动崩溃在 {guard.get('module') or '未知模块'}"
                  f"{(' + ' + str(guard.get('offset'))) if guard.get('offset') else ''}。"
                  f"游戏已更新到 {game['label']}，当前 CounterStrikeSharp "
                  f"{installed or '未知'} 低于适配所需的 {MIN_CSS_VERSION}，"
                  "点「更新换肤/插件」安装适配版。")
    elif stale:
        status = "stale"
        title = "游戏比模组新，插件版本可能偏旧"
        detail = (f"游戏 {game['label']} 晚于模组构建日期 {mod.get('date')}。"
                  f"若进图闪退，把 CounterStrikeSharp 更新到 {MIN_CSS_VERSION} 或更高。")
    else:
        status = "ok"
        title = "版本匹配"
        detail = f"游戏 {game['label']}，模组构建于 {mod.get('date') or '未知'}，时间上兼容。"
    return {
        "status": status, "title": title, "detail": detail,
        "game": game, "mod": mod,
        "installedCss": installed,
        "pkgCss": pkg_css,
        "minCss": MIN_CSS_VERSION,
        "adapted": adapted,
        "metamod": metamod,
        "pkgMetamod": pkg_metamod,
        "minMetamod": MIN_MM_VERSION,
        "metamodOk": mm_ok,
        "invsim": inv,
        "mounts": mounts,
        "runtime": runtime,
        "runtimeOk": runtime_ok,
        "botHider": hider,
        "botHiderVersion": hider_ver,
        "minBotHider": HIDER_MIN_VERSION,
        "suspended": bool(guard.get("suspended")),
        "brokenAt": guard.get("at", ""),
        "lastLaunch": guard.get("lastLaunch", ""),
        "app": APP_VERSION,
    }


# --------------------------------------------------------------------------
# 启动崩溃看护：崩了就自动把模组摘下来，保证游戏永远打得开
# --------------------------------------------------------------------------

_guard_running = False

# 连续几次「同一处崩溃」才认定模组真的坏了。1 次太武断：
# 显存 / 覆盖层 / 地图导致的偶发崩溃也会被算进去，而隔离一次就会让用户
# 换不了肤、bot 退回原版名字，代价远大于再启动一次。
CRASH_STRIKES = 2


def _cs2_running() -> bool:
    if os.name != "nt":
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq cs2.exe", "/NH"],
                             capture_output=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return b"cs2.exe" in out.stdout.lower()
    except Exception:
        return False


def _crash_since(when: float) -> dict:
    """查事件日志里 since 之后 cs2.exe 的 APPCRASH 记录（崩溃模块 / 异常码 / 偏移）。"""
    if os.name != "nt":
        return {}
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(when - 5))
    script = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        f"$s=[datetime]::ParseExact('{stamp}','yyyy-MM-ddTHH:mm:ss',$null);"
        "Get-WinEvent -FilterHashtable @{LogName='Application';StartTime=$s;Id=1000} "
        "-ErrorAction SilentlyContinue | Where-Object {$_.Message -match 'cs2\\.exe'} "
        "| Select-Object -First 1 -ExpandProperty Message"
    )
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                             capture_output=True, timeout=30,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        text = out.stdout.decode("utf-8", "ignore")
    except Exception:
        return {}
    if "cs2.exe" not in text:
        return {}

    def pick(pattern: str) -> str:
        found = re.search(pattern, text)
        return found.group(1) if found else ""

    def short_hex(value: str) -> str:
        """0x00000000000bc62c → 0xbc62c，日志里不占地方。"""
        if not value.lower().startswith("0x"):
            return value
        digits = value[2:].lstrip("0") or "0"
        return "0x" + digits.lower()

    return {
        "module": pick(r"(?:错误模块名称|Faulting module name)\s*[:：]\s*([^\s,，|]+)"),
        "code": pick(r"(?:异常代码|Exception code)\s*[:：]\s*(0x[0-9a-fA-F]+)"),
        "offset": short_hex(pick(r"(?:错误偏移量|Fault offset)\s*[:：]\s*(0x[0-9a-fA-F]+)")),
    }


def _guard_shutdown_evidence(csgo: Path | None, since: float) -> bool:
    """从 CSSharp 原生日志里找「本次运行的 Shutdown 记录」。

    日志行形如 `[15:55:46.813] [info] CSSharp: CGameSystem::Shutdown`，
    出现在引擎开始关闭之后。有它 = 崩溃发生在退出阶段，不算启动崩溃。
    """
    if not csgo:
        return False
    log_path = csgo.parent / "bin" / "win64" / "counterstrikesharp.log"
    try:
        text = log_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    if "CGameSystem::Shutdown" not in text:
        return False
    since_sec = time.localtime(since)
    since_clock = since_sec.tm_hour * 3600 + since_sec.tm_min * 60 + since_sec.tm_sec
    for found in re.finditer(r"\[(\d{2}):(\d{2}):(\d{2})\.\d+\] \[info\] CSSharp: CGameSystem::Shutdown",
                             text):
        clock = int(found.group(1)) * 3600 + int(found.group(2)) * 60 + int(found.group(3))
        # 跨零点：日志时间比启动时间小很多也算「之后」
        if clock >= since_clock - 5 or since_clock - clock > 12 * 3600:
            return True
    return False


def suspend_mods(state: dict, paths: dict, reason: str = "") -> dict:
    """摘掉 metamod 挂载，但**保留 overrides/botprofile.vpk**。

    以前这里用的是「在线原版」模板，连 botprofile 覆盖一起摘掉，结果隔离之后
    bot 立刻退回原版的「机器人 1/2/3」和默认头像 —— 用户看到的就是
    「换肤和强化人机都没了、名字变成机器人」。现在保留 vpk 覆盖，
    即使插件全停，bot 的强度、名字来源仍然是模组那份。
    """
    csgo = paths.get("csgo")
    if not csgo:
        raise RuntimeError("没有找到 CS2 安装目录")
    target = csgo / "gameinfo.gi"
    try:
        text = gameinfo_text("boost", csgo)
    except Exception:
        text = ""
    if not text or "addons/metamod" in text:
        # 兜底：直接按行删掉 metamod 挂载，别退回到连 overrides 一起丢的在线模板
        try:
            text = gameinfo_drop_item(read_text(target), "csgo/addons/metamod")
        except Exception:  # noqa: BLE001
            text = ""
    if not text:
        raise RuntimeError("找不到可用的 gameinfo 模板，请用 Steam「验证文件完整性」修复")
    ledger = Ledger(csgo)
    ledger.put_bytes(target, text.encode("utf-8"))
    ledger.save()
    guard = state.setdefault("guard", {})
    guard["suspended"] = True
    guard["suspendedAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
    if reason:
        guard["note"] = reason
    # 隔离状态下按「免插件强化」跑：cfg 不再写插件专属 cvar，botprofile 覆盖照旧生效
    if state.get("mode") in ("offline", "skin"):
        state["mode"] = "boost"
    log(state, "已摘掉插件挂载（文件都还在，可一键装回）：现在按「免插件强化」启动，"
               "bot 难度 / 名字不受影响，只有换肤和插件级 AI 暂停")
    return {"suspended": True}


def resume_mods(state: dict, paths: dict) -> dict:
    guard = state.setdefault("guard", {})
    guard["suspended"] = False
    guard["broken"] = False
    guard["note"] = ""
    if state.get("mode") == "boost":
        state["mode"] = "offline"
        log(state, "已切回「离线全功能」，准备重新挂载插件")
    check = ensure_ready(state, paths, repair=True, quiet=True)
    log(state, "已恢复模组挂载" + ("，自检通过" if check.get("ok") else "，自检仍有问题（见日志）"),
        "info" if check.get("ok") else "error")
    return {"suspended": False, "selfCheck": check}


def start_guard_watch(state: dict) -> None:
    global _guard_running
    if _guard_running or os.name != "nt":
        return
    _guard_running = True
    threading.Thread(target=_guard_loop, args=(time.time(),), daemon=True).start()


def _guard_loop(since: float) -> None:
    global _guard_running
    try:
        deadline = time.time() + 90
        appeared = False
        while time.time() < deadline:
            if _cs2_running():
                appeared = True
                break
            time.sleep(2)
        if not appeared:
            return
        # 进程起来后看 150 秒：熬过去就算正常启动（后续崩不崩不在守护范围）
        alive = True
        deadline = time.time() + 150
        while time.time() < deadline:
            time.sleep(3)
            if not _cs2_running():
                alive = False
                break
        if alive:
            with _lock:
                state = load_state()
                guard = state.setdefault("guard", {})
                guard["lastLaunch"] = time.strftime("%Y-%m-%d %H:%M:%S")
                # 熬过去了就清零：崩溃计数只认「连续」
                guard["strikes"] = 0
                guard["broken"] = False
                guard.pop("sig", None)
                save_state(state)
            return
        crash = _crash_since(since)
        with _lock:
            state = load_state()
            guard = state.setdefault("guard", {})
            if not crash:
                # 正常退出（进菜单后自己关掉）或者事件日志没记录：不改判定
                save_state(state)
                return
            if _guard_shutdown_evidence((resolve_paths(state) or {}).get("csgo"), since):
                # 退出游戏那一下崩的（CSSharp 卸载 .NET 时固定崩在 0x2a896）：
                # 游戏内一切正常，别判成「模组不兼容」把插件摘了
                guard["broken"] = False
                guard["strikes"] = 0
                guard["lastLaunch"] = time.strftime("%Y-%m-%d %H:%M:%S")
                guard["note"] = ""
                guard.pop("sig", None)
                log(state, f"CS2 退出时崩溃（{crash.get('module') or '未知模块'} "
                           f"{crash.get('code') or ''} {crash.get('offset') or ''}）："
                           "只发生在关游戏那一下，游戏内换肤/强化不受影响，模组保持启用")
                save_state(state)
                return
            sig = "|".join([crash.get("module", ""), crash.get("code", ""), crash.get("offset", "")])
            strikes = int(guard.get("strikes") or 0) + 1 if guard.get("sig") == sig else 1
            guard.update({
                "broken": True,
                "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "module": crash.get("module", ""),
                "offset": crash.get("offset", ""),
                "code": crash.get("code", ""),
                "lastLaunch": "崩溃",
                "sig": sig,
                "strikes": strikes,
            })
            where = (guard["module"] or "未知模块") + " " + (guard["code"] or "") + " " + (guard["offset"] or "")
            if strikes < CRASH_STRIKES and not guard.get("suspended"):
                # 第一次崩先不动模组：偶发崩溃（Steam 覆盖层、显存、地图）很常见，
                # 一崩就永久摘掉插件，用户就变成「换不了肤、bot 变回机器人」。
                log(state, f"CS2 启动崩溃（第 {strikes} 次）：{where} → 先保留模组，"
                           f"再点一次启动；连续 {CRASH_STRIKES} 次崩在同一处才会自动降级", "error")
                save_state(state)
                return
            log(state, f"CS2 连续崩溃（{strikes} 次）：{where} → 自动降级到「免插件强化」保底", "error")
            if not guard.get("suspended"):
                try:
                    suspend_mods(state, resolve_paths(state), reason="连续启动崩溃后自动降级")
                except Exception as exc:  # noqa: BLE001
                    log(state, f"自动降级失败：{exc}", "error")
            save_state(state)
    finally:
        _guard_running = False


def check_mod_update() -> dict:
    """查上游最新版本，用来判断「等模组适配」有没有新东西可装。"""
    page = "https://github.com/ed0ard/CS2-Bot-Improver/releases"
    req = urllib.request.Request(
        "https://api.github.com/repos/ed0ard/CS2-Bot-Improver/releases/latest",
        headers={"User-Agent": f"CS2Workbench/{APP_VERSION}", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8", "ignore"))
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"查询失败：{exc}", "page": page}
    published = (data.get("published_at") or "")[:10]
    local = mod_build().get("date", "")
    return {
        "ok": True,
        "latest": data.get("tag_name", ""),
        "published": published,
        "local": local,
        "newer": bool(published and local and published > local),
        "page": data.get("html_url") or page,
        "notes": (data.get("body") or "").strip()[:600],
    }


# --------------------------------------------------------------------------
# 工作台自身的版本更新 / 回退（读自己的 GitHub 仓库 Release）
# --------------------------------------------------------------------------

APP_REPO = "liangyangming18-cmd/cs_trainingpanel"
APP_REPO_URL = f"https://github.com/{APP_REPO}"
APP_RELEASES_URL = f"{APP_REPO_URL}/releases"
ALLOWED_OPEN_HOSTS = ("github.com", "inventory.cstrike.app")


def _releases() -> list[dict]:
    req = urllib.request.Request(
        f"https://api.github.com/repos/{APP_REPO}/releases?per_page=30",
        headers={"User-Agent": f"CS2Workbench/{APP_VERSION}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8", "ignore"))
    return data if isinstance(data, list) else []


def app_update_check() -> dict:
    """读仓库 Release 列表：判断有没有新版、以及可以回退到哪些旧版。"""
    base = {"current": APP_VERSION, "repo": APP_REPO_URL, "page": APP_RELEASES_URL}
    try:
        raw = _releases()
    except Exception as exc:  # noqa: BLE001
        return {**base, "ok": False, "error": f"查询失败：{exc}", "versions": []}

    items: list[dict] = []
    for rel in raw:
        tag = str(rel.get("tag_name") or "").strip()
        if not tag or rel.get("draft"):
            continue
        assets = [{
            "name": a.get("name") or "",
            "size": int(a.get("size") or 0),
            "url": a.get("browser_download_url") or "",
        } for a in rel.get("assets") or []]
        items.append({
            "tag": tag,
            "version": tag.lstrip("vV"),
            "name": rel.get("name") or tag,
            "published": (rel.get("published_at") or "")[:10],
            "page": rel.get("html_url") or APP_RELEASES_URL,
            "prerelease": bool(rel.get("prerelease")),
            "notes": (rel.get("body") or "").strip()[:1500],
            "assets": assets,
        })
    if not items:
        return {**base, "ok": True, "latest": None, "newer": False, "versions": []}

    items.sort(key=lambda x: ver_tuple(x["version"]), reverse=True)
    latest = items[0]
    cur = ver_tuple(APP_VERSION)
    for item in items:
        vt = ver_tuple(item["version"])
        item["relation"] = "newer" if vt > cur else ("current" if vt == cur else "older")
    return {
        **base,
        "ok": True,
        "latest": latest,
        "newer": ver_tuple(latest["version"]) > cur,
        "versions": items,
        "page": latest["page"],
    }


def open_external(url: str) -> str:
    """只允许打开白名单里的站点，避免被页面上随便一段字符串拿去做系统调用。"""
    parts = urllib.parse.urlparse(str(url or ""))
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise RuntimeError("只支持 http/https 链接")
    host = parts.netloc.split(":")[0].lower()
    if not any(host == h or host.endswith("." + h) for h in ALLOWED_OPEN_HOSTS):
        raise RuntimeError(f"不允许打开这个站点：{host}")
    webbrowser.open(url)
    return url


# --------------------------------------------------------------------------
# 一键回退 / 升级：下载 Release 的 exe → 校验 → 替换自身 → 移交重启
# 说明：Windows 不允许覆盖正在运行的 exe，但允许改名。所以先把当前 exe
# 让开（改名成 *.old.exe），再把新文件放到正确位置，最后拉起新版本并把
# 端口交出去；老进程响应完请求就退出。
# --------------------------------------------------------------------------

UPDATE_DIR = HOME_DIR / "updates"
_INSTALL_LOCK = threading.Lock()
_INSTALL: dict = {"state": "idle", "tag": "", "pct": 0, "got": 0, "total": 0,
                  "msg": "", "error": "", "at": 0.0}
_UA = f"CS2Workbench/{APP_VERSION}"


def _install_set(**kw) -> None:
    with _INSTALL_LOCK:
        _INSTALL.update(kw)
        _INSTALL["at"] = time.time()


def install_progress() -> dict:
    with _INSTALL_LOCK:
        data = dict(_INSTALL)
    data["current"] = APP_VERSION
    data["frozen"] = FROZEN
    return data


def _release_by_tag(tag: str) -> dict:
    req = urllib.request.Request(
        f"https://api.github.com/repos/{APP_REPO}/releases/tags/{urllib.parse.quote(tag)}",
        headers={"User-Agent": _UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8", "ignore"))
    if not isinstance(data, dict) or not data.get("tag_name"):
        raise RuntimeError(f"仓库里没有 {tag} 这个版本")
    return data


def _pick_exe_asset(rel: dict) -> dict:
    cands = [a for a in (rel.get("assets") or [])
             if str(a.get("name") or "").lower().endswith(".exe")
             and int(a.get("size") or 0) > 5 * 1024 * 1024]
    if not cands:
        raise RuntimeError("这个版本没上传 exe，只能去发布页手动下载")
    cands.sort(key=lambda a: int(a.get("size") or 0), reverse=True)
    return cands[0]


def _download_asset(url: str, dest: Path, expect: int) -> None:
    """流式下载（支持断点续传与重试），过程中把进度写进 _INSTALL。"""
    part = dest.with_name(dest.name + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)
    last = ""
    for attempt in range(1, 5):
        have = part.stat().st_size if part.exists() else 0
        if expect and have > expect:
            have = 0
            part.unlink(missing_ok=True)
        headers = {"User-Agent": _UA, "Accept": "application/octet-stream"}
        if have:
            headers["Range"] = f"bytes={have}-"
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                if have and getattr(resp, "status", 200) != 206:
                    have = 0  # 服务器不认 Range，从头来
                total = int(resp.headers.get("Content-Length") or 0) + have or expect
                with open(part, "ab" if have else "wb") as fh:
                    got = have
                    _install_set(got=got, total=total,
                                 pct=int(got * 100 / total) if total else 0)
                    while True:
                        chunk = resp.read(262144)
                        if not chunk:
                            break
                        fh.write(chunk)
                        got += len(chunk)
                        _install_set(got=got,
                                     pct=int(got * 100 / total) if total else 0)
            size = part.stat().st_size
            if expect and size != expect:
                raise IOError(f"文件大小不对（{size} / {expect} 字节）")
            os.replace(part, dest)
            return
        except Exception as exc:  # noqa: BLE001
            last = str(exc)
            if attempt >= 4:
                break
            _install_set(msg=f"下载中断，正在重试（{attempt}/4）…")
            time.sleep(1.5 + attempt)
    raise RuntimeError(f"下载失败：{last}")


def _verify_exe(path: Path, tag: str) -> None:
    with open(path, "rb") as fh:
        head = fh.read(2)
    if head != b"MZ":
        raise RuntimeError("下载到的不是 Windows 程序（校验失败）")
    size = path.stat().st_size
    if size < 5 * 1024 * 1024:
        raise RuntimeError(f"安装包只有 {size} 字节，明显不完整")


def _swap_exe(src: Path, dest: Path, cur: Path) -> Path | None:
    """把下载好的新 exe 放到 dest；返回被让开的旧文件（运行中的那个）。"""
    staging = dest.with_name(dest.name + ".staging")
    shutil.copy2(src, staging)
    moved: Path | None = None
    try:
        if dest == cur:
            moved = cur.with_name(f"{cur.stem}.old{cur.suffix}")
            if moved.exists():
                try:
                    moved.unlink()
                except OSError:
                    moved = cur.with_name(f"{cur.stem}.old{int(time.time())}{cur.suffix}")
            os.rename(cur, moved)  # 运行中的 exe 允许改名
            os.replace(staging, dest)
        else:
            if dest.exists():
                dest.unlink()
            os.replace(staging, dest)
            # 老版本换个名字留在原地，交给新实例启动后清掉
            try:
                moved = cur.with_name(f"{cur.stem}.old{cur.suffix}")
                if moved.exists():
                    moved.unlink()
                os.rename(cur, moved)
            except OSError:
                moved = None
    except Exception:
        if staging.exists():
            staging.unlink(missing_ok=True)
        if moved and moved.exists() and not dest.exists():
            try:
                os.rename(moved, cur)  # 换不成就把老的可执行文件放回去
            except OSError:
                pass
        raise
    return moved


def _exe_dest(version: str) -> Path:
    """新版本的落点：沿用「CS2 Workbench vX.Y.Z.exe」这个命名（放可写目录）。"""
    return HOME_DIR / f"CS2 Workbench v{version}.exe"


def _install_worker(tag: str) -> None:
    version = tag.lstrip("vV")
    try:
        if not FROZEN:
            raise RuntimeError("源码运行模式不能自动替换，请到 Release 页手动下载 exe")
        _install_set(state="fetching", tag=tag, pct=0, got=0, total=0,
                     error="", msg=f"正在读取 {tag} 的发布信息…")
        rel = _release_by_tag(tag)
        asset = _pick_exe_asset(rel)
        name = str(asset.get("name") or f"CS2.Workbench.v{version}.exe")
        url = str(asset.get("browser_download_url") or "")
        api_url = str(asset.get("url") or "")  # API 资产地址，github.com 被挡时照样能下
        total = int(asset.get("size") or 0)
        soup = [u for u in (api_url, url) if u]
        if not soup:
            raise RuntimeError("这个版本没有可用的下载地址")
        local = UPDATE_DIR / name
        _install_set(state="downloading", total=total, msg=f"正在下载 {name}…")
        last: Exception | None = None
        for idx, src in enumerate(soup):
            try:
                _download_asset(src, local, total)
                last = None
                break
            except Exception as exc:  # noqa: BLE001
                last = exc
                local.with_name(local.name + ".part").unlink(missing_ok=True)
                if idx + 1 < len(soup):
                    _install_set(msg="这条线路不通，换备用地址重试…")
        if last is not None:
            raise last
        _install_set(state="verifying", pct=100, msg="校验安装包…")
        _verify_exe(local, tag)

        cur = Path(sys.executable).resolve()
        dest = _exe_dest(version)
        _install_set(state="switching", msg=f"正在替换为 {tag} 并重启…")
        moved = _swap_exe(local, dest, cur)
        if moved:
            try:
                moved.unlink()  # 有时能删（换个进程拉起后就没句柄了），删不掉留给新实例
            except OSError:
                pass

        args = [str(dest), "--handoff", str(os.getpid())]
        if os.environ.get("WB_NO_WINDOW") == "1":
            args.append("--background")
        subprocess.Popen(args, cwd=str(dest.parent), close_fds=True)
        _install_set(state="done", msg=f"已切换到 {tag}，正在启动新版本…")
        time.sleep(2.0)
        os._exit(0)  # 让出端口，新实例接管
    except Exception as exc:  # noqa: BLE001
        _install_set(state="error", error=str(exc), msg="安装失败")


def start_install(tag: str) -> dict:
    tag = str(tag or "").strip()
    if not re.fullmatch(r"[vV]?\d+(\.\d+){1,3}", tag):
        raise RuntimeError("版本号格式不对")
    if not tag.lower().startswith("v"):
        tag = "v" + tag
    cur = install_progress()
    if cur.get("state") in ("fetching", "downloading", "verifying", "switching"):
        raise RuntimeError("已经有一个版本正在安装，等它跑完")
    if not FROZEN:
        raise RuntimeError("源码运行模式不能自动替换自身，请到 Release 页手动下载 exe")
    _install_set(state="fetching", tag=tag, pct=0, got=0, total=0, error="",
                 msg=f"准备安装 {tag}…")
    threading.Thread(target=_install_worker, args=(tag,), name="wb-install", daemon=True).start()
    return {"started": True, "tag": tag, "current": APP_VERSION}


def _wait_pid_exit(pid: int, timeout: float) -> None:
    """等指定进程退出 —— 老版本让出端口和 exe 句柄后，新版本才能接管。"""
    if os.name != "nt" or pid <= 0:
        return
    try:
        import ctypes  # noqa: PLC0415

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x00100000, False, int(pid))  # SYNCHRONIZE
        if not handle:
            time.sleep(1.5)  # 已经退出了
            return
        try:
            kernel32.WaitForSingleObject(handle, int(max(1.0, timeout) * 1000))
        finally:
            kernel32.CloseHandle(handle)
        time.sleep(0.6)
    except Exception:  # noqa: BLE001
        time.sleep(2.0)


def _purge_older_exes(state: dict) -> list[str]:
    """同一个目录里堆着好几个旧版 exe 时，最容易点错启动旧版本 —— 顺手清掉。

    只删「名字里带版本号、且低于当前版本」的 exe，当前这个永远不碰。
    """
    if not FROZEN:
        return []
    cur = Path(sys.executable).resolve()
    cur_ver = ver_tuple(APP_VERSION)
    removed: list[str] = []
    for path in HOME_DIR.glob("CS2 Workbench v*.exe"):
        if path.resolve() == cur:
            continue
        found = re.search(r"v(\d+(?:\.\d+)*)\.exe$", path.name, re.I)
        if not found:
            continue
        if ver_tuple(found.group(1)) >= cur_ver:
            continue
        try:
            path.unlink()
            removed.append(path.name)
        except OSError:
            continue  # 正被别的实例占用，下次再说
    if removed:
        log(state, "已清理目录里的旧版 exe：" + "、".join(removed))
    return removed


def _cleanup_old_exes() -> None:
    """升级后清理残留：*.old.exe 与被替换下来的安装包。"""
    def run() -> None:
        pats = [(HOME_DIR, "*.old.exe"), (APP_DIR, "*.old.exe"), (UPDATE_DIR, "*")]
        for _ in range(10):
            left = 0
            for folder, pattern in pats:
                if not folder.is_dir():
                    continue
                for path in folder.glob(pattern):
                    if path.name.startswith("."):
                        continue
                    try:
                        if path.is_file():
                            path.unlink()
                        else:
                            left += 1
                    except OSError:
                        left += 1
            if left == 0:
                return
            time.sleep(2.0)

    threading.Thread(target=run, name="wb-cleanup", daemon=True).start()




# --------------------------------------------------------------------------
# 常驻运行：启动文件夹快捷方式 + 由资源管理器拉起独立进程
# （不用 schtasks —— 普通用户就能做，也不需要管理员权限）
# --------------------------------------------------------------------------

STARTUP_LNK = "CS2 Workbench.lnk"
LAUNCH_FLAGS = HOME_DIR / "launch.flags"
_persist_cache: dict = {"at": 0.0, "data": {}}


def _startup_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _startup_link() -> Path:
    return _startup_dir() / STARTUP_LNK


def _launch_target() -> tuple[str, str]:
    """(目标程序, 参数) —— 桌面/启动文件夹快捷方式与 shell 启动共用。"""
    if FROZEN:
        return str(Path(sys.executable).resolve()), "--background"
    pyw = Path(sys.executable).with_name("pythonw.exe")
    interp = pyw if pyw.exists() else Path(sys.executable)
    return str(interp), f'"{APP_DIR / "server.py"}" --background'


def _make_lnk(lnk: Path, target: str, args: str, workdir: str, icon: str, desc: str) -> None:
    def q(value) -> str:
        return str(value).replace("'", "''")

    script = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');"
        "$s.TargetPath='{target}';"
        "$s.Arguments='{args}';"
        "$s.WorkingDirectory='{cwd}';"
        "$s.IconLocation='{icon},0';"
        "$s.Description='{desc}';"
        "$s.Save()"
    ).format(lnk=q(lnk), target=q(target), args=q(args), cwd=q(workdir),
             icon=q(icon), desc=q(desc))
    lnk.parent.mkdir(parents=True, exist_ok=True)
    # 用 -EncodedCommand 传脚本：路径和描述里有中文，直接走命令行会按 ANSI 解码成乱码
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            capture_output=True, timeout=40,
        )
        code, out = proc.returncode, (proc.stdout or b"") + (proc.stderr or b"")
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"调用 PowerShell 失败：{exc}") from exc
    if code != 0 or not lnk.exists():
        detail = out.decode("gbk", "ignore").strip() or out.decode("utf-8", "ignore").strip()
        raise RuntimeError("创建快捷方式失败：" + detail[:200])


def persist_status(force: bool = False) -> dict:
    now = time.time()
    if not force and now - _persist_cache["at"] < 5 and _persist_cache["data"]:
        return _persist_cache["data"]
    link = _startup_link()
    data = {
        "installed": link.exists(),
        "link": str(link),
        "startupDir": str(_startup_dir()),
        "exe": _launch_target()[0],
    }
    _persist_cache.update({"at": now, "data": data})
    return data


def _lnk_target(lnk: Path) -> str:
    """从 .lnk 里捞出目标 exe 路径（不依赖 COM）。

    .lnk 里的字符串按"能不能用 ANSI 表示"决定存法：纯 ASCII 路径是单字节存，
    带中文的才是 UTF-16。只按 UTF-16 解会读不到前者，等于把这个检查废掉。
    """
    try:
        data = lnk.read_bytes()
    except OSError:
        return ""
    found: list[str] = []
    for enc in ("utf-16-le", "mbcs", "latin-1"):
        try:
            text = data.decode(enc, errors="ignore")
        except LookupError:
            continue
        found = re.findall(r"[A-Za-z]:\\[^\x00-\x1f\"<>|*?]{3,220}\.exe", text)
        if found:
            break
    return found[-1] if found else ""


def _refresh_launch_link(state: dict) -> None:
    """升级 / 回退换了 exe 文件名后，把开机自启的快捷方式指过去。"""
    if not FROZEN:
        return
    cur = str(Path(sys.executable).resolve())
    link = _startup_link()
    if link.exists() and state.get("launchFixFor") != cur:
        target = _lnk_target(link)
        # 读不出目标时，退回「上次记录的 exe 和现在不一样」这个判断
        stale = (target and target.lower() != cur.lower()) or (not target and state.get("launchExe") not in (None, "", cur))
        if stale:
            try:
                _make_lnk(link, cur, "--background", str(APP_DIR), cur,
                          "CS2 Workbench（-insecure 人机 + 换肤）")
                log(state, f"开机自启已指向当前版本：{Path(cur).name}")
                state["launchFixFor"] = cur
            except Exception as exc:  # noqa: BLE001
                # 不记 launchFixFor：下次启动再试。曾经在这里记了，结果一次写失败
                # （快捷方式被占用）就把自启永久留在已删除的旧 exe 上。
                log(state, f"更新开机自启失败（不影响使用，下次启动重试）：{exc}", "error")
    state["launchExe"] = cur


def _spawn_independent() -> None:
    """让资源管理器把 exe 拉起来 —— 父进程是 explorer，脱离当前进程树。"""
    LAUNCH_FLAGS.write_text("takeover=1\nbackground=1\n", encoding="utf-8")
    target, _args = _launch_target()
    if FROZEN:
        subprocess.Popen(["explorer.exe", target], close_fds=True)
    else:
        subprocess.Popen([sys.executable, str(APP_DIR / "server.py"), "--takeover", "--background"],
                         cwd=str(APP_DIR), close_fds=True)


def persist_action(state: dict, action: str) -> dict:
    action = (action or "").strip().lower()

    if action == "install":
        target, args = _launch_target()
        _make_lnk(_startup_link(), target, args, str(APP_DIR), target,
                  "CS2 Workbench（-insecure 人机 + 换肤）")
        state["launchExe"] = target  # 升级换了 exe 名字后据此重建快捷方式
        log(state, "已放入启动文件夹：登录 Windows 后自动在后台启动，不依赖终端或任何宿主程序")
        _spawn_independent()
        log(state, "正在把服务交给独立进程接管（约 2 秒）")
        _persist_cache["at"] = 0.0
        return persist_status(force=True)

    if action in ("remove", "uninstall", "disable", "delete"):
        link = _startup_link()
        if link.exists():
            try:
                link.unlink()
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(f"删除快捷方式失败：{exc}") from exc
        log(state, "已移除开机自启（当前运行的服务不受影响）")
        _persist_cache["at"] = 0.0
        return persist_status(force=True)

    raise RuntimeError("未知的常驻操作")


def _desktop_dir() -> Path:
    home = Path(os.environ.get("USERPROFILE", str(Path.home())))
    for cand in (home / "Desktop", home / "OneDrive" / "Desktop", home / "桌面"):
        if cand.is_dir():
            return cand
    return home / "Desktop"


def make_shortcut(state: dict, paths: dict) -> dict:
    """在桌面放一个「CS2 人机对局」快捷方式：不经过工作台也能带 -insecure 开局。"""
    if state.get("mode") == "online":
        raise RuntimeError("当前是「在线原版」模式，快捷方式会被 Steam 拒绝启动，请先切到离线人机")
    write_cfgs(state, paths)
    steam_exe = paths.get("steamExe")
    if not steam_exe:
        raise RuntimeError("没有找到 Steam 安装位置")

    args = ["-applaunch", "730"] + build_launch_args(state, paths)
    lnk = _desktop_dir() / "CS2 人机对局.lnk"
    icon = paths["exe"] if paths.get("exe") else steam_exe

    _make_lnk(lnk, str(steam_exe), subprocess.list2cmdline(args),
              str(Path(steam_exe).parent), str(icon),
              "CS2 人机对局（-insecure，强化 AI + 换肤）")
    log(state, f"已在桌面创建快捷方式：{lnk.name}")
    return {"path": str(lnk), "args": build_launch_args(state, paths)}


# --------------------------------------------------------------------------
# 内置 JSON 接口（只给 InventorySimulator 插件读库存，不提供任何网页）
# --------------------------------------------------------------------------

class PluginHandler(BaseHTTPRequestHandler):
    """插件用的小接口：/api/equipped/v5/<steamid>.json 与少量回写确认。

    界面是原生窗口，不经过这里；这里只回 JSON，永远不会返回 HTML。
    """

    server_version = "CS2Workbench/" + APP_VERSION

    def log_message(self, fmt, *args):  # noqa: A003
        pass

    def send_json(self, data, code=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        route = urllib.parse.urlparse(self.path).path
        if route.startswith("/api/equipped/v5/"):
            # 插件按官方 API 的格式向本机要库存，这样它能走自己的正常流程
            # （连接时拉取、游戏内 !ws 刷新），完全离线。
            state = load_state()
            match = re.match(r"/api/equipped/v5/(\d+)\.json", route)
            steam_id = match.group(1) if match else ""
            payload = build_inventory(state)
            has_any = bool(payload["tWeapons"] or payload["ctWeapons"]
                           or payload["knives"] or payload["gloves"])
            if not has_any or (state.get("steamId") and steam_id != state["steamId"]):
                payload = {"agents": {}, "collectible": None, "ctWeapons": {}, "gloves": {},
                           "graffiti": None, "knives": {}, "loadout": None, "musicKit": None,
                           "pet": None, "tWeapons": {}}
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            global _last_served
            now = time.time()
            if now - _last_served > 30 and has_any:
                _last_served = now
                with _lock:
                    st = load_state()
                    st["lastServedAt"] = time.strftime("%H:%M:%S")
                    log(st, f"已向客户端下发库存（{steam_id}）")
                    save_state(st)
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if route == "/api/ping":
            self.send_json({
                "ok": True,
                "app": "CS2Workbench",
                "version": APP_VERSION,
                "pid": os.getpid(),
                "port": RUNTIME_PORT,
                "uptime": int(time.time() - START_TS),
                "home": str(HOME_DIR),
            })
            return
        self.send_error(404)

    def do_POST(self):
        route = urllib.parse.urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            try:
                self.rfile.read(length)
            except Exception:  # noqa: BLE001
                pass
        if route == "/api/shutdown":
            self.send_json({"ok": True})

            def _bye() -> None:
                try:
                    self.server.shutdown()
                except Exception:  # noqa: BLE001
                    pass
                _request_exit()

            threading.Timer(0.2, _bye).start()
            return
        if route in ("/api/increment-item-stattrak", "/api/consume-item-spray", "/api/sign-in"):
            # 插件在离线模式下仍会回写 StatTrak / 喷漆消耗，这里直接吞掉
            self.send_json({"ok": True})
            return
        self.send_error(404)


class ApiCore:
    """界面直接调用的逻辑层：与原来的 HTTP 接口一一对应，但不走网络。"""

    def api_state(self) -> dict:
        state = load_state()
        paths = resolve_paths(state)
        detected_id = ""
        if not state.get("steamId"):
            detected_id = detect_steam_id(paths["steam"])
        return {
            "paths": {
                "cs2Root": str(paths["cs2Root"]) if paths["cs2Root"] else "",
                "csgo": str(paths["csgo"]) if paths["csgo"] else "",
                "exe": str(paths["exe"]) if paths["exe"] else "",
                "steam": str(paths["steam"]) if paths["steam"] else "",
                "steamExe": str(paths["steamExe"]) if paths["steamExe"] else "",
            },
            "health": health(state, paths),
            "state": {("%s" % k): v for k, v in state.items() if not k.startswith("_")},
            "detectedSteamId": detected_id,
            "meta": {
                "modes": MODES,
                "gamemodes": GAMEMODES,
                "maps": MAPS,
                "difficulty": DIFFICULTY_LABEL,
                "presets": BOT_PRESETS,
                "loadouts": BOT_LOADOUTS,
                "botcfg": read_bot_cfg(state, paths),
                "botSync": state.get("botSync") or {},
                "selfCheck": state.get("selfCheck") or {},
                "pkgBot": str(PKG_BOT),
                "pkgInv": str(PKG_INV),
                "botDir": str(bot_improver_dir(state) or ""),
                "persist": persist_status(),
                "compat": compat_report(state, paths),
                "app": APP_VERSION,
                "repo": APP_REPO_URL,
                "releases": APP_RELEASES_URL,
                "site": SITE_URL,
                "frozen": FROZEN,
                "home": str(HOME_DIR),
            },
        }

    def api_action(self, route, payload, state, paths):
        if route == "/api/detect":
            state["cs2Root"] = str(paths["cs2Root"]) if paths["cs2Root"] else ""
            state["steamId"] = detect_steam_id(paths["steam"]) or state.get("steamId", "")
            if not paths["cs2Root"]:
                raise RuntimeError("自动探测失败，请手动填写 CS2 安装目录")
            log(state, f"已定位 CS2：{paths['cs2Root']}")
            return {"cs2Root": str(paths["cs2Root"]), "steamId": state["steamId"]}

        if route == "/api/path":
            root = Path(str(payload.get("cs2Root", "")).strip().strip('"'))
            if not (root / "game" / "bin" / "win64" / "cs2.exe").exists():
                raise RuntimeError("该目录下没有 game/bin/win64/cs2.exe")
            state["cs2Root"] = str(root)
            log(state, f"CS2 目录已设为 {root}")
            return {"cs2Root": str(root)}

        if route == "/api/install":
            guard = state.setdefault("guard", {})
            guard.update({"broken": False, "suspended": False, "note": ""})
            result = install(state, paths)
            # 装完立刻把状态对齐：gameinfo 挂载 + 难度 vpk + 插件 cfg
            result["selfCheck"] = ensure_ready(state, paths, quiet=True)
            if state.get("mode") == "offline":
                set_difficulty(state, paths, state.get("difficulty", "Medium"))
            hydrate_from_bot_cfg(state, paths)
            write_cfgs(state, paths)
            return result

        if route == "/api/plugins/repair":
            guard = state.setdefault("guard", {})
            result = repair_plugins(state, paths)
            if result.get("adapted"):
                guard.update({"broken": False, "suspended": False, "note": ""})
            result["selfCheck"] = ensure_ready(state, paths, repair=True, quiet=True)
            write_cfgs(state, paths)
            return result

        if route == "/api/uninstall":
            return uninstall(state, paths)

        if route == "/api/verify":
            result = verify_clean(paths)
            log(state, "环境校验：" + ("干净，可以安全进入在线对局" if result["clean"] else "仍有残留 → " + "；".join(result["issues"])))
            return result

        if route == "/api/online/repair":
            result = repair_online(state, paths)
            return result

        if route == "/api/steam/validate":
            csgo = paths.get("csgo")
            build = game_build_id(csgo) if csgo else ""
            cache = gameinfo_cache_file(csgo, build)
            try:
                if cache.exists():
                    cache.unlink()  # 让校验后的新文件重新归档
            except OSError:
                pass
            open_steam_validate()
            log(state, "已让 Steam 校验 CS2 文件：等右下角校验跑完，"
                       "gameinfo.gi 会重下一份官方原件，之后直接进官匹")
            return {"build": build, "steam": "steam://validate/730"}

        if route == "/api/repair":
            result = ensure_ready(state, paths, repair=True)
            write_cfgs(state, paths)
            log(state, "一键自检：" + ("已全部修复（" + "、".join(result["fixed"]) + "）"
                                       if result["fixed"] else
                                       ("环境正常" if result["ok"] else "仍有问题 → " + "、".join(result["missing"]))),
                "info" if result["ok"] else "error")
            return result

        if route == "/api/source":
            source = payload.get("source", "site")
            if source not in ("site", "local"):
                raise RuntimeError("皮肤来源只能是 site / local")
            state["skinSource"] = source
            write_cfgs(state, paths)
            log(state, "皮肤来源 → " + ("inventory.cstrike.app（官网实时）" if source == "site" else "工作台本地库存"))
            return {"skinSource": source}

        if route == "/api/site/pull":
            steam_id = str(payload.get("steamId") or state.get("steamId") or "").strip()
            if steam_id:
                state["steamId"] = steam_id
            return pull_site_inventory(state, steam_id)

        if route == "/api/site/save-local":
            # 把当前编辑的库存另存为本地来源（不写入官网）
            state["skinSource"] = "local"
            write_cfgs(state, paths)
            return save_inventory(state, paths)

        if route == "/api/mode":
            set_mode(state, paths, payload.get("mode", "offline"))
            if state["mode"] in ("offline", "boost"):
                set_difficulty(state, paths, state.get("difficulty", "Medium"))
                write_cfgs(state, paths)
            return {"mode": state["mode"]}

        if route == "/api/difficulty":
            set_difficulty(state, paths, payload.get("level", "Medium"))
            return {"difficulty": state["difficulty"]}

        if route == "/api/match":
            match = payload.get("match") or {}
            state["match"].update({k: v for k, v in match.items() if k in DEFAULT_STATE["match"]})
            for key in ("aim", "nades"):
                if key in payload:
                    state[key] = payload[key]
            write_cfgs(state, paths)
            return {"match": state["match"], "cfg": match_cfg_text(state).splitlines(),
                    "botcfg": read_bot_cfg(state, paths)}

        if route == "/api/botcfg":
            action = str(payload.get("action") or "save")
            if action == "read":
                hydrate_from_bot_cfg(state, paths)
                return {"match": state["match"], "aim": state.get("aim"), "nades": state.get("nades"),
                        "botcfg": read_bot_cfg(state, paths)}
            if "preset" in payload:
                preset = str(payload["preset"])
                if preset not in BOT_PRESETS:
                    raise RuntimeError(f"未知预设：{preset}")
                state["match"]["preset"] = preset
            for key in ("loadout", "botGrenades", "ecoLimit", "c4timer", "botQuota"):
                if key in payload:
                    state["match"][key] = payload[key]
            for key in ("aim", "nades"):
                if key in payload:
                    state[key] = payload[key]
            sync = sync_bot_cfg(state, paths)
            write_cfgs(state, paths)
            log(state, f"已同步插件预设：{BOT_PRESETS[active_preset(state)]['label']}")
            return {**sync, "match": state["match"], "aim": state.get("aim"),
                    "nades": state.get("nades"), "botcfg": read_bot_cfg(state, paths)}

        if route == "/api/invsim":
            state["invsim"].update({k: v for k, v in (payload.get("invsim") or {}).items()
                                    if k in DEFAULT_STATE["invsim"]})
            write_cfgs(state, paths)
            return {"invsim": state["invsim"]}

        if route == "/api/inventory":
            if "inventory" in payload:
                state["inventory"] = payload["inventory"]
            if "steamId" in payload:
                state["steamId"] = str(payload["steamId"]).strip()
            return save_inventory(state, paths)

        if route == "/api/inventory/preview":
            if "inventory" in payload:
                state["inventory"] = payload["inventory"]
            return {"payload": {state.get("steamId", "<steamid>"): build_inventory(state)}}

        if route == "/api/launch":
            if "match" in payload:
                state["match"].update(payload["match"])
            return launch(state, paths, use_steam=bool(payload.get("useSteam", True)))

        if route == "/api/safe-launch":
            # 原版启动：摘掉 metamod 挂载（模组文件保留），保证一定进得去
            if "match" in payload:
                state["match"].update(payload["match"])
            suspend_mods(state, paths, reason="手动切到原版启动")
            return launch(state, paths, use_steam=bool(payload.get("useSteam", True)))

        if route == "/api/mods/resume":
            return resume_mods(state, paths)

        if route == "/api/mods/suspend":
            return suspend_mods(state, paths, reason="手动隔离模组")

        if route == "/api/update/check":
            return app_update_check()

        if route == "/api/update/install":
            result = start_install(payload.get("tag", ""))
            log(state, f"开始安装 {result['tag']}（当前 v{APP_VERSION}）→ 下载后自动替换并重启")
            return result

        if route == "/api/open-url":
            return {"url": open_external(payload.get("url", ""))}

        if route == "/api/compat/check":
            result = check_mod_update()
            if result.get("ok"):
                log(state, f"上游最新版本 {result['latest']}（{result['published']}），"
                    + ("有更新可装 → " if result.get("newer") else "暂无更新，") + result["page"])
            else:
                log(state, result.get("error", "查询更新失败"), "error")
            return result

        if route == "/api/preset":
            # 用目录随机生成一套皮肤
            preset = payload.get("preset") or {}
            rarity = preset.get("rarity", "")
            catalog = json.loads((DATA_DIR / "catalog.json").read_text(encoding="utf-8"))
            import random

            rng = random.Random(preset.get("seed") or None)
            order = {"covert": 5, "classified": 4, "restricted": 3, "milSpec": 2, "industrial": 1}
            min_rank = order.get(rarity, 0)
            inventory = {"2": {"weapons": {}}, "3": {"weapons": {}}}
            for team in ("2", "3"):
                for weapon in catalog["weapons"]:
                    pool = [p for p in weapon["paints"] if order.get(p["rarity"], 0) >= min_rank]
                    if not pool:
                        continue
                    paint = rng.choice(pool)
                    inventory[team]["weapons"][str(weapon["def"])] = {
                        "paint": paint["kit"],
                        "wear": round(rng.uniform(max(0.0, paint["wearMin"]), min(0.6, paint["wearMax"])), 3),
                    }
                knife = rng.choice(catalog["knives"])
                finish = rng.choice(knife["finishes"])
                inventory[team]["knife"] = {"def": knife["def"], "paint": finish["kit"], "wear": 0.02}
                glove = rng.choice([g for g in catalog["gloves"] if g["finishes"]])
                gfinish = rng.choice(glove["finishes"])
                inventory[team]["gloves"] = {"def": glove["def"], "paint": gfinish["kit"], "wear": 0.12}
            state["inventory"] = inventory
            log(state, "已生成随机皮肤套装（未写入磁盘，记得点保存）")
            return {"inventory": inventory}

        if route == "/api/open":
            target = payload.get("target", "csgo")
            csgo = paths["csgo"]
            table = {
                "csgo": csgo,
                "overrides": csgo / "overrides" if csgo else None,
                "inventory": csgo / "addons" / "counterstrikesharp" / "configs" / "plugins" / "InventorySimulator" if csgo else None,
                "botcfg": csgo / "addons" / "counterstrikesharp" / "configs" / "plugins" if csgo else None,
                "botcfgdir": bot_cfg_dir(state),
                "workbench": HOME_DIR,
                "mods": MODS_ROOT,
                "bot": bot_improver_dir(state),
                "startup": _startup_dir(),
            }
            path = table.get(target)
            if target == "bot" and not path:
                raise RuntimeError("找不到 CS2BotImprover 目录，请确认它还在 Downloads 下")
            if not path or not Path(path).exists():
                raise RuntimeError("目录不存在")
            _open_in_explorer(Path(path))
            log(state, f"已在资源管理器中打开：{path}")
            return {"path": str(path)}

        if route == "/api/persist":
            return persist_action(state, payload.get("action", ""))

        if route == "/api/shortcut":
            return make_shortcut(state, paths)

        if route == "/api/site/open":
            webbrowser.open(SITE_URL)
            return {"url": SITE_URL}

        if route == "/api/log/clear":
            state["log"] = []
            return {}

        raise RuntimeError(f"未知接口：{route}")



_api_core = ApiCore()


def snapshot() -> dict:
    """界面读的整份数据：状态 + 体检 + 路径 + 元信息。"""
    with _lock:
        return _api_core.api_state()


def dispatch(route: str, payload: dict | None = None) -> dict:
    """界面直接调用的「接口」——和原来的 HTTP API 同一个实现，但不过网络。"""
    with _lock:
        state = load_state()
        paths = resolve_paths(state)
        if not state.get("steamId"):
            state["steamId"] = detect_steam_id(paths["steam"])
        result = _api_core.api_action(route, payload or {}, state, paths)
        save_state(state)
        return {"ok": True, "result": result, "state": _api_core.api_state()}


def catalog() -> dict:
    """皮肤目录（武器 / 刀 / 手套），读一次后缓存在内存里。"""
    global _CATALOG
    if _CATALOG is None:
        try:
            _CATALOG = json.loads((DATA_DIR / "catalog.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _CATALOG = {"weapons": [], "knives": [], "gloves": []}
    return _CATALOG


_CATALOG: dict | None = None


def startup_check() -> None:
    """开机自检：对齐挂载 / 插件 / 难度 / cfg，换版本后清旧 exe。"""
    try:
        state = load_state()
        paths = resolve_paths(state)
        if paths["csgo"]:
            # 在线原版模式（多半刚删完模组打官匹）：只校准 gameinfo，不写 cfg
            if (state.get("mode") or "") != "online":
                hydrate_from_bot_cfg(state, paths)
            ensure_ready(state, paths, repair=True)
            if (state.get("mode") or "") != "online":
                write_cfgs(state, paths)
        save_state(state)
    except Exception:  # noqa: BLE001
        pass

    if FROZEN:
        _cleanup_old_exes()
        try:
            state = load_state()
            _purge_older_exes(state)
            _refresh_launch_link(state)
            save_state(state)
        except Exception:  # noqa: BLE001
            pass


def existing_instance() -> int | None:
    """已有实例在跑就直接复用，避免开一堆进程。"""
    for port in range(8787, 8800):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=0.6) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if data.get("app") == "CS2Workbench":
                return port
        except Exception:
            continue
    return None


def _wait_for_instance(timeout: float = 15.0) -> int | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        port = existing_instance()
        if port:
            return port
        time.sleep(0.3)
    return None


def _shutdown_instance(port: int) -> None:
    """请已经占着端口的老实例自己退出（常驻任务接管时用）。"""
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/shutdown",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        urllib.request.urlopen(request, timeout=3).read()
    except Exception:  # noqa: BLE001
        pass


_MUTEX_HANDLE = None


def _acquire_instance_lock(timeout: float = 10.0) -> bool:
    """Windows 命名互斥量：保证同一时刻只有一个进程在监听。

    只靠端口不行 —— SO_REUSEADDR 在 Windows 上允许多个进程同时绑 8787，
    请求会随机落到老进程上（会出现「接口忽然不认了」这种怪现象）。
    """
    global _MUTEX_HANDLE
    if os.name != "nt":
        return True
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:  # noqa: BLE001
        return True

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)

    deadline = time.time() + timeout
    while True:
        handle = kernel32.CreateMutexW(None, True, "Local\\CS2Workbench-Instance")
        err = ctypes.get_last_error()
        if handle:
            if err != 183:  # ERROR_ALREADY_EXISTS
                _MUTEX_HANDLE = handle
                return True
            kernel32.CloseHandle(handle)
        elif err not in (183,):
            return True  # 系统不给建，不拿它当阻塞条件
        if time.time() >= deadline:
            return False
        time.sleep(0.4)


def _relaunch_detached() -> bool:
    """把自己以「脱离父进程」的方式重新拉起（仅在设了 WB_DETACH=1 时用）。

    从终端 / 批处理里启动时，宿主窗口一关，Windows 会把整棵进程树收掉，
    浏览器里就只剩 Failed to fetch。这里用 DETACHED_PROCESS +
    CREATE_BREAKAWAY_FROM_JOB 另起一个独立进程，宿主关掉也不影响服务。

    双击启动（父进程是 explorer）本来就是独立进程，所以默认不走这条路，
    免得 onefile 解包两次、白等十秒。
    """
    if os.name != "nt" or not FROZEN:
        return False
    if os.environ.get("WB_DETACHED") == "1" or os.environ.get("WB_DETACH") != "1":
        return False

    env = dict(os.environ)
    env["WB_DETACHED"] = "1"
    env["WB_NO_WINDOW"] = "1"  # 父进程只负责把窗口带起来

    DETACHED_PROCESS = 0x00000008
    CREATE_NEW_PROCESS_GROUP = 0x00000200
    CREATE_BREAKAWAY_FROM_JOB = 0x01000000
    for flags in (DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB,
                  DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP):
        try:
            subprocess.Popen(
                [sys.executable],
                creationflags=flags,
                env=env,
                cwd=str(APP_DIR),
                close_fds=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except OSError:
            continue
    return False


# --------------------------------------------------------------------------
# 启动：原生窗口 + 插件用的本机 JSON 接口
# --------------------------------------------------------------------------

_EXIT_HOOK = None


def enable_dpi_awareness() -> None:
    """必须在 import tkinter 之前调用，否则窗口会按 96dpi 建好后被系统缩小一圈。"""
    if os.name != "nt":
        return
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:  # noqa: BLE001
        pass


def _msgbox(text: str, title: str = "CS2 Workbench", flags: int = 0x10) -> None:
    """没有控制台时用系统对话框把话说明白（只用标准库 ctypes）。"""
    if os.name != "nt":
        print(f"{title}: {text}")
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, text, title, flags)  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        print(f"{title}: {text}")


def _request_exit() -> None:
    """体面退出：有窗口就交给窗口关（服务随之停），没有就直接结束进程。"""
    hook = _EXIT_HOOK
    if hook is not None:
        try:
            hook()
            return
        except Exception:  # noqa: BLE001
            pass
    os._exit(0)


def _focus_existing_window() -> bool:
    """已有实例在跑：把它的窗口提到最前，而不是再开一个。"""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        found: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _visit(hwnd, _lparam):
            length = user32.GetWindowTextLengthW(hwnd)
            if length:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if buf.value.startswith("CS2 Workbench"):
                    found.append(int(hwnd))
            return True

        user32.EnumWindows(_visit, 0)
        if not found:
            return False
        hwnd = found[0]
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:  # noqa: BLE001
        return False


def _read_launch_flags() -> None:
    """「设为常驻」触发的独立进程会写 launch.flags，让新进程静默接管。"""
    global TAKEOVER
    if not LAUNCH_FLAGS.exists():
        return
    try:
        flags = LAUNCH_FLAGS.read_text(encoding="utf-8", errors="ignore")
        LAUNCH_FLAGS.unlink()
        if "takeover=1" in flags:
            TAKEOVER = True
        if "nobrowser=1" in flags or "background=1" in flags:
            os.environ["WB_NO_WINDOW"] = "1"
    except Exception:  # noqa: BLE001
        pass


def _bind_plugin_server(start_port: int) -> tuple[ThreadingHTTPServer, int]:
    """只监听本机回环：给换肤插件回库存 JSON。端口被占就顺延。"""
    last: Exception | None = None
    for candidate in (*range(start_port, start_port + 13), 0):
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", candidate), PluginHandler)
            httpd.daemon_threads = True
            return httpd, int(httpd.server_address[1])
        except OSError as exc:  # noqa: PERF203
            last = exc
    raise RuntimeError(f"无法监听本机端口：{last}")


def _serve_forever(httpd: ThreadingHTTPServer) -> None:
    while True:
        try:
            httpd.serve_forever(poll_interval=0.5)
            break
        except KeyboardInterrupt:
            break
        except Exception as exc:  # noqa: BLE001
            print(f"接口异常：{exc}，2 秒后自动恢复")
            time.sleep(2)


def main() -> None:
    global RUNTIME_PORT, TAKEOVER

    _read_launch_flags()

    if HANDOFF_PID:
        # 升级 / 回退：老进程正在退出，等它让出端口，不要挂到它身上
        _wait_pid_exit(HANDOFF_PID, 60)
        for _ in range(80):
            if not existing_instance():
                break
            time.sleep(0.25)
        TAKEOVER = True

    background = ("--background" in _ARGS or "--no-window" in _ARGS
                  or os.environ.get("WB_NO_WINDOW") == "1")

    already = existing_instance()
    if already:
        if TAKEOVER:
            time.sleep(1.0)
            _shutdown_instance(already)
            for _ in range(80):
                if not existing_instance():
                    break
                time.sleep(0.25)
        else:
            if _focus_existing_window():
                return
            _msgbox("工作台已经在后台常驻运行。\n\n"
                    "想看到窗口：先在任务管理器结束旧的 CS2 Workbench 进程，再双击程序。",
                    "CS2 Workbench")
            return

    locked = _acquire_instance_lock(10.0)
    if not locked:
        port = _wait_for_instance(6.0)
        if port:
            if _focus_existing_window():
                return
            _msgbox("工作台已经在本机运行，但窗口没能唤到前面。\n\n"
                    "可以先结束旧进程再启动，或在「部署 → 常驻运行」里取消常驻。",
                    "CS2 Workbench")
            return
        # 锁被占着却没人应答（上次被强杀留下的僵尸锁）：换一组端口照样跑
        print("独占锁被占用但服务无响应，改在备用端口启动")

    httpd, port = _bind_plugin_server(8787 if locked else 8800)
    RUNTIME_PORT = port
    server_thread = threading.Thread(target=_serve_forever, args=(httpd,),
                                     name="wb-plugin-api", daemon=True)
    server_thread.start()

    if background:
        # 后台常驻也要自检：桌面快捷方式直接开局时，没人会点开窗口去修挂载
        try:
            startup_check()
        except Exception:  # noqa: BLE001
            pass
        print("=" * 56)
        print(f"  CS2 工作台 v{APP_VERSION} 已在后台运行（不显示窗口）")
        print(f"  库存接口 http://127.0.0.1:{port}/api/equipped/v5/<steamid>.json")
        print("  Ctrl+C 停止")
        print("=" * 56)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
        try:
            httpd.shutdown()
        except Exception:  # noqa: BLE001
            pass
        return

    enable_dpi_awareness()  # 先声明 DPI 感知，再让 tkinter 创建窗口
    try:
        from wbui.app import WorkbenchApp
    except Exception:  # noqa: BLE001
        detail = traceback.format_exc()
        try:
            (HOME_DIR / "startup-error.log").write_text(detail, encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
        _msgbox(f"界面模块加载失败：\n\n{detail[-1200:]}", "CS2 Workbench 启动失败")
        httpd.shutdown()
        return

    app = WorkbenchApp(plugin_port=port, startup=startup_check)
    _EXIT_HOOK = app.request_quit
    try:
        app.run()
    finally:
        try:
            httpd.shutdown()
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    try:
        main()
    except Exception:
        detail = traceback.format_exc()
        try:
            (HOME_DIR / "startup-error.log").write_text(detail, encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
        if FROZEN and os.name == "nt":
            try:
                import ctypes

                ctypes.windll.user32.MessageBoxW(  # type: ignore[attr-defined]
                    0, detail[-1200:], "CS2 Workbench 启动失败", 0x10)
            except Exception:  # noqa: BLE001
                pass
        else:
            print(detail)
