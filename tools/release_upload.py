#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用本机 git 已保存的凭据发布 Release（不把 token 写进命令行或日志）。

用法：python tools/release_upload.py [--tag v2.1.1] [--notes release-notes.md]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "liangyangming18-cmd/cs_trainingpanel"
API = "https://api.github.com"
UPLOADS = "https://uploads.github.com"


def git_token() -> str:
    """从 git credential helper 取 github.com 的密码（token），只留在内存里。"""
    try:
        out = subprocess.run(
            ["git", "credential", "fill"],
            input="protocol=https\nhost=github.com\n\n",
            capture_output=True, text=True, cwd=ROOT, timeout=30,
        )
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(f"读取 git 凭据失败：{exc}")
    for line in out.stdout.splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("git 里没有 github.com 的凭据，请先 git push 一次或设置 GITHUB_TOKEN")


def request(method: str, url: str, token: str, data: bytes | None = None,
            content_type: str = "application/json", retries: int = 3) -> dict:
    last = None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": content_type,
            "User-Agent": "CS2Workbench-release",
        })
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                body = resp.read()
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            if exc.code in (401, 403, 404, 422):
                raise SystemExit(f"{method} {url} → {exc.code} {detail}")
            last = f"{exc.code} {detail}"
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
        time.sleep(3 * (attempt + 1))
    raise SystemExit(f"{method} {url} 重试失败：{last}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="")
    ap.add_argument("--notes", default="release-notes.md")
    ap.add_argument("--title", default="")
    args = ap.parse_args()

    version = args.tag.lstrip("v")
    if not version:
        import re
        found = re.search(r'APP_VERSION\s*=\s*"([^"]+)"',
                          (ROOT / "server.py").read_text(encoding="utf-8"))
        if not found:
            raise SystemExit("server.py 里找不到 APP_VERSION")
        version = found.group(1)
    tag = "v" + version
    notes = (ROOT / args.notes).read_text(encoding="utf-8")
    exe = ROOT / f"CS2 Workbench v{version}.exe"
    if not exe.exists():
        raise SystemExit(f"找不到 exe：{exe}")

    token = git_token()
    # 标题默认取 notes 第一行（形如 "## v2.2.1 — ..."），避免写死某一版的文案
    first_line = next((ln.strip() for ln in notes.splitlines() if ln.strip()), "")
    title = args.title or first_line.lstrip("# ").strip() or f"CS2 Workbench {tag}"

    rel = None
    try:
        rel = request("GET", f"{API}/repos/{REPO}/releases/tags/{tag}", token)
        print(f"Release 已存在：{rel.get('html_url')}")
        rel = request("PATCH", f"{API}/repos/{REPO}/releases/{rel['id']}", token,
                      json.dumps({"body": notes, "name": title}, ensure_ascii=False).encode())
    except SystemExit as exc:
        if "→ 404" not in str(exc):
            raise
        payload = {"tag_name": tag, "name": title, "body": notes,
                   "draft": False, "prerelease": False}
        rel = request("POST", f"{API}/repos/{REPO}/releases", token,
                      json.dumps(payload, ensure_ascii=False).encode())
        print(f"Release 已创建：{rel.get('html_url')}")

    assets = {a["name"]: a for a in rel.get("assets", [])}
    name = f"CS2.Workbench.{tag}.exe"
    if name in assets:
        print(f"附件已存在，跳过上传：{name}（{assets[name]['size']:,} B）")
        return 0

    print(f"上传 {exe.name}（{exe.stat().st_size:,} B）…")
    url = f"{UPLOADS}/repos/{REPO}/releases/{rel['id']}/assets?name={name}"
    data = exe.read_bytes()
    asset = request("POST", url, token, data, content_type="application/octet-stream", retries=4)
    print(f"完成：{asset.get('name')} {asset.get('size', 0):,} B")
    print(f"下载地址：{asset.get('browser_download_url')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
