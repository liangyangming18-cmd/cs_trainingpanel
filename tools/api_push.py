#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""github.com 的 git 端口被代理挡住时，走 api.github.com 的 Git Data API 同步提交。

用法：python tools/api_push.py <base_sha> <head_sha> <message>
"""
from __future__ import annotations

import base64
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import release_upload as ru  # noqa: E402


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                          check=True).stdout.strip()


def main() -> int:
    if len(sys.argv) < 4:
        print(__doc__)
        return 2
    base, head, message = sys.argv[1], sys.argv[2], sys.argv[3]
    token = ru.git_token()

    ref = ru.request("GET", f"{ru.API}/repos/{ru.REPO}/git/ref/heads/main", token)
    remote_head = ref["object"]["sha"]
    print("remote main:", remote_head)
    if not remote_head.startswith(base) and not base.startswith(remote_head[:7]):
        print(f"!! 远端 main 不是 {base}，停下来避免覆盖别人的提交")
        return 3
    base = remote_head

    try:
        files = git("diff", "--name-only", base, head).splitlines()
    except subprocess.CalledProcessError:
        # 远端提交本地还没有（走 API 建的）：按本地 head 的上一提交算改动
        files = git("diff", "--name-only", f"{head}~1", head).splitlines()
    files = [f for f in files if f.strip()]
    print("changed:", files)

    tree_items = []
    for path in files:
        target = ROOT / path
        if not target.exists():
            # 删除的文件：tree 里把 sha 置空，Git 会按删除处理
            tree_items.append({"path": path, "mode": "100644", "type": "blob", "sha": None})
            print("  delete", path)
            continue
        data = target.read_bytes()
        blob = ru.request("POST", f"{ru.API}/repos/{ru.REPO}/git/blobs", token,
                          json.dumps({"content": base64.b64encode(data).decode("ascii"),
                                      "encoding": "base64"}).encode())
        tree_items.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
        print("  blob", path, blob["sha"][:8])
    # 保持可执行位（本仓库没有，占位）

    base_commit = ru.request("GET", f"{ru.API}/repos/{ru.REPO}/git/commits/{base}", token)
    tree = ru.request("POST", f"{ru.API}/repos/{ru.REPO}/git/trees", token,
                      json.dumps({"base_tree": base_commit["tree"]["sha"], "tree": tree_items}).encode())
    commit = ru.request("POST", f"{ru.API}/repos/{ru.REPO}/git/commits", token,
                        json.dumps({"message": message, "tree": tree["sha"], "parents": [base]}).encode())
    print("new commit:", commit["sha"])
    ru.request("PATCH", f"{ru.API}/repos/{ru.REPO}/git/refs/heads/main", token,
               json.dumps({"sha": commit["sha"], "force": False}).encode())
    print("main 已更新")
    return 0


if __name__ == "__main__":
    sys.exit(main())
