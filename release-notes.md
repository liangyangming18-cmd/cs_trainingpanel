## v3.1.1 — 单文件 exe 瘦身一半：79.0 MB → 39.7 MB

还是同一个程序、同样双击即用，只是包里不再装用不到的东西。

| 原来占体积的 | 怎么处理 |
| --- | --- |
| 模组包 `payload.zip` 71.9 MB | 换成 `payload.tar.xz`（LZMA 整包压缩）→ **28.8 MB**，解包用标准库 `tarfile`，只有首次启动多几秒 |
| `metamod/bin/` 里 40 MB 别的游戏二进制 | dota / deadlock / tf2 / css / hl2dm / dods / doi / insurgency / blade / mcv / pvkii / outbreak 这些 `metamod.2.*.dll` 一个都用不到，只保留 `bin/win64/server.dll`（Metamod 的 loader）和 `bin/win64/metamod.2.cs2.dll` |
| `Microsoft.AspNetCore.App` 29 MB | CSSharp 的 `CounterStrikeSharp.API.runtimeconfig.json` 只声明 `Microsoft.NETCore.App`，这套共享框架是冗余的 |
| 用不到的 Python 模块 | 排掉 `unittest` / `pydoc` / `doctest` / `lib2to3` / `distutils` / `setuptools` / `pip` |

### 验证

- **空目录独立运行**：复制到 `%TEMP%` 后 `--background` 启动，14.5 秒内接口通、
  自动解出 `mods/`、生成 `state.json` / `ledger.json`，`/api/shutdown` 干净退出。
- **砍掉 ASP.NET Core 后插件还全在**：把 `Microsoft.AspNetCore.App` 改名移走再重启游戏，
  `log-all` 里 30 个插件全部 `Finished loading`，没有缺程序集 / 加载失败（2026-12-13 实测）。
- **包内关键文件和原来那份能正常加载的安装逐字节一致**：
  `metamod/bin/win64/server.dll`、`metamod.2.cs2.dll`、`counterstrikesharp.dll` 的 sha256 前缀相同。
- 七个页面 + 明暗主题冒烟全过。

### 兼容

- 解包同时认新的 `payload.tar.xz` 和旧的 `payload.zip`；
- 包内容变了会按新包重写 `mods/`，不会留旧文件（`.payload-version` 记的是文件名 + 大小 + 时间）；
- 用法没变：下载 → 双击 → 等窗口。不需要 Python / .NET / 浏览器 / WebView2。

### 下载

- `CS2.Workbench.v3.1.1.exe`（**39.7 MB**，单文件，双击即用）

## v2.6.1 — 好友联机：控制台又能看到 `[Server] SV:  ServerSteamID=…` 了

### 现象

以前进图后控制台会打一行地址，好友复制下来 `connect` 就能进：

```
[Server] SV:  ServerSteamID=[A:1:3894967309:52847] (90298972579068941)
```

这一版之前，这行完全不出现，好友没有任何可以连的地址。

### 根因

工作台生成的对局 cfg 里固定写着 `sv_lan 1`。按 Valve 的说明，`sv_lan 1` 是
「LAN 服务器：无心跳、无 Steam 认证、只允许 Class C 局域网」——LAN 模式下
引擎压根不会向 Steam 注册这台服务器，自然没有 `ServerSteamID`，也连不进来。

| 项 | 改前（`sv_lan 1`） | 改后（`sv_lan 0`） |
| --- | --- | --- |
| `sv_lan` | `true` | `false` |
| `status` 里的 `steamid` | `[I:1:0] (72057594037927936)`（无效） | `[A:1:…] (…)`（真实服务器身份） |
| 控制台 | 没有那行地址 | `SteamGameServer_Init() OK, logging on to Steam` → `SV:  ServerSteamID=[A:1:1079144474:52962] (90299463684485146).` → `Gameserver logged on to Steam` → `AuthStatus (steamid:…):  OK` |
| 好友联机 | 无地址可连 | `connect [A:1:…] (90299…)` 可进 |

### 改了什么

- `wb_match.cfg` 与 `gamemode_<模式>_server.cfg` 固定写 **`sv_lan 0`**。
  默认值本来就是 0，显式写一次是防止旧配置或别的 cfg 又把它带回 1。
- cfg 里加两行 `echo` 提示，进图后控制台直接告诉你「翻到哪一行、怎么发给好友」。
- 对局页「附加启动参数」下面加了同一段说明；想只在本机/纯局域网玩，在那里填
  `+sv_lan 1` 即可（它在 cfg 之后执行，会覆盖成 LAN 模式 —— 这种模式不连 Steam，
  也就没有那条地址）。

### 用法

1. 进图后按 `~` 打开控制台，往上翻到 `[Server] SV:  ServerSteamID=[A:1:…] (数字)`
2. 把这一整串原样发给好友
3. 好友在控制台输入 `connect [A:1:…] (数字)` 即可进来

连不上先确认：双方 CS2 版本一致、主机 Steam 在线、Windows 防火墙放行 27015/UDP。

### 下载

- `CS2.Workbench.v2.6.1.exe`（单文件，双击即用）

## v2.5.1 — 强化人机 / 换肤失效已修 + 界面改成原生窗口

这版做两件事：把「文件全绿、进游戏却没皮肤、人机没变强」的真因找出来并修掉；
以及把界面从「网页塞进 WebView2」换成真正的 Windows 原生窗口。

### 1) 换肤 / 强化人机失效：挂载写在了 `Game csgo` 后面

引擎按 SearchPaths 顺序找 `bin/win64/server.dll`。`Game csgo` 排在挂载行前面时，
先命中的是官方那个 34MB 的 `server.dll`，Metamod 的 loader 永远遮蔽不上 ——
`gameinfo.gi` 看着完全正确、自检全绿，进游戏却一个插件都不加载。

| 项 | 错序时 | 修正后 |
| --- | --- | --- |
| `cs2.exe` 进程里的模块 | 只有 `server.dll`（34.5MB，官方） | `metamod.2.cs2.dll` + `BotController` / `BotHider` / `BotVision` + `counterstrikesharp` |
| `counterstrikesharp.log` | 无本次运行记录 | 10~11 个插件逐个 `Finished loading` |
| 换肤 / 强化 | 全部不生效 | InventorySimulator、BotHiderImpl、Bot AI 等全部加载 |

改了什么：

- **插入点改回 `Game csgo` 之前**，顺序 `csgo/overrides/botprofile.vpk` → `csgo/addons/metamod`，
  与模组自带模板一致；增删仍严格对称，删掉两条挂载后与 Valve 原件**逐字节相同**。
- **自检识别「有挂载但位置错」**：新增 `gameinfo_mounts().orderOk`，兼容卡片直接亮
  「Metamod 挂载位置不对（插件不会加载）」，「更新换肤与插件」会把两行原地挪回去（按字节写，CRLF 不动）。
- **读文件按字节**：`ensure_gameinfo_mounts()` 改用 `read_bytes()`，避免 CRLF 被归一成 LF 后官匹哈希不对。
- **退出崩溃不再误判**：CSSharp 关游戏时固定崩在 `counterstrikesharp.dll+0x2a896`（0xc0000409）。
  现在读日志里的 `CGameSystem::Shutdown` 判定为退出崩溃：只记日志，模组保持启用、崩溃计数清零。
- **新增「上次进图」实测行**：直接读 `counterstrikesharp/logs/log-all*.txt`，显示
  「上次进图 15:54 · 10 个插件（含换肤 / 真人身份）」。文件全绿但插件没加载时一眼就能看出来。

### 2) 界面：从网页套壳改成原生窗口

| 改动 | 说明 |
| --- | --- |
| **删掉网页层** | `web/`（HTML/CSS/JS）、WebView2、pywebview、浏览器兜底全部移除；exe 里不再有任何 HTML |
| **七个页面用 Tk 原生控件重写** | 左侧导航、卡片、芯片、开关、滑杆、下拉框、表格都是 Windows 自己的控件；明暗主题即时切换 |
| **逻辑直连** | 界面和后端在同一进程里直接调用，不再经过 `127.0.0.1:8787` 的网页；只有换肤插件读库存保留一个本机 JSON 接口（只回 JSON，不返回 HTML） |
| **不依赖运行库** | 不需要 WebView2、不需要浏览器、不需要装 Python；双击就是原生窗口，关窗口即退出 |
| **窗口更稳** | 再双击只会把已有窗口提到前面；常驻模式改用 `--background`（只跑后台与库存接口） |
| **体积** | 79.0 MB（比带 WebView2 桥接的旧版还小） |

### 3) 实测

| 场景 | 结果 |
| --- | --- |
| 错序 gameinfo | 自检 `orderOk: false` → 一键修复后 `true`；四模式来回切，删挂载后与原件逐字节一致 |
| 实机进图（2026-12-05 15:53） | `log-all` 里 10 个插件全部 `Finished loading`（含 InventorySimulator、BotHiderImpl），进图后 BotAimImprover 已接管瞄准 |
| exe 冒烟 | 七个页面 + 明暗主题各跑一遍无异常；`/api/equipped/v5/<steamid>.json` 返回 tWeapons / ctWeapons / knives / gloves |
| 关游戏 | CSSharp 退出崩溃仍在上游存在，但工作台判定为「退出时崩溃」，不再降级、不再摘模组 |

### 下载

- `CS2.Workbench.v2.5.1.exe`（单文件，双击即用）
- 已装旧版：设置 → 历史版本 / 回退 → 「升级并安装」；或在部署页点一次「更新换肤与插件」把挂载顺序修好

## v2.4.2 — 删完模组进不了官匹（游戏文件无签名）已修
