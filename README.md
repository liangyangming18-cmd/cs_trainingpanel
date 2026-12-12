# CS2 WORKBENCH v3.1.1

把「强化的离线人机」和「服务器端换肤」捏成一个本地工作台，全部在 `-insecure` 离线环境下运行。

- 人机 AI：[ed0ard/CS2-Bot-Improver](https://github.com/ed0ard/CS2-Bot-Improver)（Metamod + CounterStrikeSharp 插件组 + botprofile 覆盖）
- 换肤：[ianlucas/cs2-inventory-simulator](https://github.com/ianlucas/cs2-css-inventory-simulator)（服务器端 InventorySimulator 插件，皮肤取自 [inventory.cstrike.app](https://inventory.cstrike.app)）
- 界面：**原生 Windows 窗口**（Tk 控件，不是网页、不需要 WebView2、不会打开浏览器），Windows 11 Fluent 配色（跟随系统明暗、Segoe UI、卡片/芯片/开关/滑杆）；后端是 Python 标准库，打包成单文件 exe

**当前版本 v3.1.1**（程序名就是 `CS2 Workbench v3.1.1.exe`，界面左上角与底部命令栏同步显示）

### v3.1.1 改了什么（同一个 exe，体积砍掉一半：79.0 MB → 39.7 MB）

| 改动 | 说明 |
| --- | --- |
| **模组包换成 LZMA 整包压缩** | 以前是 `payload.zip`（deflate 逐文件压，71.9 MB），现在是 `payload.tar.xz`（LZMA 整包，28.8 MB）。解包用标准库 `tarfile`，只有首次启动多花几秒，之后不再重复解 |
| **只带 CS2 用得上的 Metamod 二进制** | `addons/metamod/bin/` 里躺着 dota / deadlock / tf2 / css / hl2dm 等十几个游戏的 `metamod.2.*.dll`，一共 40 MB，本作用不到一个。现在只打 `bin/win64/server.dll`（Metamod 的 loader，遮蔽官方 server.dll 靠它）和 `bin/win64/metamod.2.cs2.dll` |
| **去掉 ASP.NET Core 运行时** | CSSharp 的 `CounterStrikeSharp.API.runtimeconfig.json` 只声明 `Microsoft.NETCore.App`，`Microsoft.AspNetCore.App`（29 MB）是纯冗余。实测把这 29 MB 移走后重启游戏，30 个插件全部 `Finished loading`、没有任何缺程序集报错 |
| **顺手排掉用不到的 Python 模块** | `unittest` / `pydoc` / `doctest` / `lib2to3` / `distutils` / `setuptools` / `pip` 等 |
| **结果** | **79.0 MB → 39.7 MB（-50%）**，仍是单文件、免安装、免运行库，下载下来双击就能用；解包后的 `mods/` 也从 170 MB 降到 102 MB |
| **兼容** | 解包同时认 `payload.tar.xz` 和旧的 `payload.zip`；新版首次启动会按新包重写 `mods/`（stamp 变了），旧文件不会残留 |

### v2.6.1 改了什么（好友联机拿不到 `[Server] SV: ServerSteamID=` 地址）

| 改动 | 说明 |
| --- | --- |
| **根因：生成的 cfg 把服务器写成了 LAN 模式** | 对局配置里固定有一行 `sv_lan 1`。按 Valve 的说明，这是「LAN 服务器：无心跳、无 Steam 认证、只允许 Class C 局域网」——引擎根本不会向 Steam 注册这台服务器，控制台自然不打印 `[Server] SV:  ServerSteamID=[A:1:…] (数字)`，好友也没有可以 `connect` 的地址 |
| **实测证据** | 改前：`sv_lan = true`，`status` 里 `steamid : [I:1:0]`（无效，没登录 Steam）。改成 0 之后同一台机器重启服务器，控制台按顺序出现：`SteamGameServer_Init() OK, logging on to Steam` → `SV:  ServerSteamID=[A:1:1079144474:52962] (90299463684485146).` → `Gameserver logged on to Steam` → `AuthStatus (steamid:…):  OK` → `Spawn Server: de_dust2`，地址正常显示、可以连 |
| **修法** | `wb_match.cfg` 与 `gamemode_*_server.cfg` 里固定写 **`sv_lan 0`**（默认值本来就是 0，显式写一次是防止旧配置或别的 cfg 又把它带回 1），并在启动时往控制台打两行提示，指明去哪一行复制地址 |
| **用法** | 进图后按 `~` 打开控制台，往上翻到 `[Server] SV:  ServerSteamID=[A:1:…] (90299…)`，把这一整串原样发给好友；他在控制台输入 `connect [A:1:…] (90299…)` 就能进来（双方 CS2 版本要一致；连不上先确认 Windows 防火墙放行了 27015/UDP） |
| **只想本机 / 纯局域网玩** | 对局页「附加启动参数」里填 `+sv_lan 1` 即可（它在 cfg 之后执行，会覆盖成 LAN 模式）；这种模式下不连 Steam，也就没有那条地址 |

### v2.5.1 改了什么（换肤 / 强化人机失效的真因 + 界面改为原生窗口）

| 改动 | 说明 |
| --- | --- |
| **根因：两条挂载插错了位置** | v2.4.2 为了修官匹哈希，改成「在 Valve 原件上增删挂载行」，但插入点选的是 `Game core` **后面**。引擎按 SearchPaths 顺序找 `bin/win64/server.dll`：`Game csgo` 排前面就先命中官方那个 34MB 的 server.dll，Metamod 的 loader 永远遮蔽不上 —— 文件看着完全正确、自检全绿，进游戏却一个插件都不加载 |
| **实测证据** | 错序时 `cs2.exe` 进程里只有 `server.dll`（34.5MB，官方），没有 `metamod.2.cs2.dll` / `counterstrikesharp.dll`，`counterstrikesharp.log` 也没有本次运行记录；把两行挪到 `Game csgo` 之前再启动，进程里出现 `metamod.2.cs2.dll` + `BotController` / `BotHider` / `BotVision` + `counterstrikesharp`，日志里 11 个插件全部 `Finished loading`（含 InventorySimulator、BotHiderImpl） |
| **修法** | 挂载行统一插在 `Game csgo` 之前，顺序仍是 `overrides/botprofile.vpk` → `addons/metamod`，与模组自带模板一致；增删依旧严格对称，删掉挂载后与 Valve 原件逐字节相同（实测 reversible=True） |
| **自检能识别「有挂载但位置错」** | 以前只判断字符串在不在，位置错了照样报 ✓。现在 `gameinfo_mounts()` 多返回 `orderOk`，兼容卡片会直接亮「Metamod 挂载位置不对（插件不会加载）」，自检 / 「更新换肤与插件」会把挂载原地挪回去，且按字节写回、保留 CRLF |
| **退出时的崩溃不再当成启动崩溃** | CounterStrikeSharp 在**关掉游戏**那一下会固定崩在 `counterstrikesharp.dll+0x2a896`（0xc0000409）。游戏内一切正常，但旧守卫把它记成「CS2 启动崩溃」，连续两次就摘掉模组 → 下次启动回原版，用户看到的就是「换肤和强化人机都没了」。现在读 CSSharp 日志里的 `CGameSystem::Shutdown`：判定为退出崩溃时只记一条日志，模组保持启用、崩溃计数清零 |
| **界面彻底去网页化** | 旧版是 HTML/CSS/JS 跑在 WebView2 里（本质仍是网页壳），现在删掉 `web/`、WebView2、pywebview 和浏览器兜底，七个页面全部用 **Tk 原生控件**重写：左侧导航、卡片、芯片、开关、滑杆、下拉框、表格都是 Windows 自己的控件，逻辑直接调用后端函数（不再经过 `127.0.0.1:8787` 的网页）。exe 内只保留一个本机 **JSON 接口**给换肤插件读库存（只回 JSON，绝不返回 HTML） |
| **上手就看得见"到底加没加载"** | 任务说明里最坑的是「文件全绿、进游戏没效果」。新的兼容卡片直接读 `counterstrikesharp/logs/log-all*.txt`，显示「上次进图 15:54 · 10 个插件（含换肤 / 真人身份）」；概览的就绪检查也多一项「上次进图插件真的加载了」，一眼分清是环境没配好还是根本没进图 |

> 已经装过 v2.4.2 的机器：打开工作台 → 部署页点一次「更新换肤与插件」即可（自检会自动把挂载挪回 `Game csgo` 前面），不用重装游戏文件。
>
> 真实运行证据（本机 2026-12-05 15:53 那一局）：`metamod.2.cs2.dll` + `counterstrikesharp` 都进了 `cs2.exe`，`log-all` 里 `Bot AI`、`BotAimImprover`、`BotControllerImpl`、`BotHiderImpl`、`InventorySimulator`、`NadeSystem` 等 10 个插件全部 `Finished loading`，进图后 `BotAimImprover` 已开始接管瞄准。

### v2.4.2 改了什么（删完模组进不了官匹：游戏文件无签名）

| 改动 | 说明 |
| --- | --- |
| **真凶是 gameinfo.gi** | 点完「一键删除全部模组文件」后进官匹会弹「系统检测到您的一些游戏文件无签名或签名无效」。原因：旧版写回的是模组自带的 `backup/Online/gameinfo.gi`，它比 Valve 原件多一行 `"cl_interp_parallel" "1"`（30 字节）。VAC 按哈希校验这个文件，差一个字节就拒绝进 VAC 服务器 |
| **官方原件按 build 归档** | 见到「不含挂载行」的 `gameinfo.gi` 就以 `steam.inf` 的 `ClientVersion` 存成 `data/gameinfo/<build>.gi`（包里已带 2000951 那份，26580 字节） |
| **按字节还原** | 删除全部 / 切换模式都不再写模板，而是在原件上增删那两条挂载行，`CRLF` 原样保留、增删可逆；还原后与原件逐字节一致 |
| **两个新按钮** | 「修复官匹（写回官方文件）」`POST /api/online/repair`、「Steam 校验 CS2 文件」`POST /api/steam/validate`（`steam://validate/730`） |
| **残留补齐** | `addons/BotController|BotHider|BotVision` 是插件运行时自建目录（logs/config/gamedata），以前不在台账里，现在一并清掉 |

### v2.4.1 改了什么（换肤 / 强化人机恢复，bot 名字与头像回到真人）

| 改动 | 说明 |
| --- | --- |
| **找到真正的崩溃源** | `BotHider 0.7.1` 在 CS2 1.42 上进图约 20 秒必崩（`tier0.dll+0xbc62c` / `counterstrikesharp.dll+0x2a896`）。它是给 bot 换真人名字与 SteamID 的插件，崩了之后工作台就把整套插件当"不兼容"隔离，换肤、强化人机、bot 名字全跟着没了 |
| **BotHider 升到 0.7.2** | 上游 2026-11-24 修的正是这个进图崩溃。安装 / 自检 / 一键修复都会读 dll 里的版本号，低于 `0.7.2` 就升级并把 `.disabled` / `.off` 改回启用 —— bot 的名字、头像、计分板徽章重新和真人一致 |
| **崩溃守卫不再一崩就隔离** | 第 1 次崩溃只记日志、保留模组，提示再启动一次；连续 2 次崩在同一模块同一偏移才降级；成功进图（活过 150 秒）计数清零 |
| **降级也不丢 botprofile** | 隔离用的模板保留 `csgo/overrides/botprofile.vpk`，只摘 `addons/metamod`。就算真降级，bot 的难度与名字来源仍在，只是没有换肤与插件级 AI |
| **兼容面板新增「真人身份」** | 显示 BotHider 版本，缺失或过旧时亮黄并给出「更新换肤与插件」入口 |

### v2.3.2 改了什么（基线退回 v2.1.1 + 一键升级 / 回退）

| 改动 | 说明 |
| --- | --- |
| **功能基线回到 v2.1.1** | v2.2.1 的「只读镜像」和 v2.2.2 的「内嵌面板 + 回写模组包」都去掉了。对局页照旧能改能存，但只写工作台自己的 `game/csgo/cfg/wb_match.cfg` 与 `gamemode_<模式>_server.cfg`，**不再碰 `CS2BotImprover` 里的任何文件**——模组包设置归它自己的 `Panel.exe` 管 |
| **组件保持不退回** | 模组包仍是 v1.4.10，Metamod `2.0.0.1494`、CounterStrikeSharp `1.0.381`、换肤 `3.8.3` 照旧 |
| **设置页可一键换版本** | 「历史版本 / 回退」每个版本后面直接是「升级并安装 / 回退并安装 / 重新安装」：后台下载 Release 里的 exe（断点续传 + 重试 4 次）→ 校验 MZ 头与字节数 → 当前 exe 改名让位 → 新文件就位 → 拉起重启 → 老进程让出端口后退出 |
| **进度看得见** | 版本卡片里有进度条（已下载 / 总大小）与阶段提示（下载 → 校验 → 替换 → 启动），换完页面自动刷新到新版本；失败会停在错误状态并说明原因，原程序不受影响 |
| **保守边界** | 只认本仓库 Release 的 `.exe`、要求 > 5 MB 且有 MZ 头；只动工作台自己的程序文件，`state.json` / `ledger.json` / 库存 / 模组包一律不碰；换版本后开机自启的快捷方式会自动改指新文件名 |

> 想装回旧版不用再手动覆盖：设置 → 历史版本 / 回退 → 点「回退并安装」即可，装完页面自己刷新。

### v2.1.1 改了什么（跟进 CS2 2026-11-30 更新）

CS2 更新后换肤和强化人机一起失效，根因不在插件本身：

| 被改坏的地方 | 后果 |
| --- | --- |
| `gameinfo.gi` 换回官方版，`csgo/addons/metamod` 挂载行消失 | Metamod 不加载，所有插件形同不存在 |
| `addons/counterstrikesharp` 下的二进制被清空 | 只剩空目录，CounterStrikeSharp 主程序与 API 都没了 |
| 旧版 Metamod 钩不住新版 `server.dll` | 即使挂上也会闪退或签名失效 |

对应修复：

| 改动 | 说明 |
| --- | --- |
| **组件全升到适配版** | Metamod `2.0.0-dev+1490 → 2.0.0.1494`；CounterStrikeSharp `1.0.381`（补齐 bin / api / shared / dotnet / lang / source 全套）；InventorySimulator `3.5.2 → 3.8.3` |
| **一键修复升级成整套复原** | 「更新换肤与插件」现在按序补：CSS 核心（含 dotnet）→ Metamod 二进制 → 挂载 vdf → `gameinfo.gi` 挂载点 → 换肤插件与签名库；大小相同即跳过，`configs` 与库存配置不动 |
| **兼容体检更细** | 分别识别「运行时缺文件 / 挂载点丢失 / Metamod 偏旧 / 换肤插件非最新」四种情况，缺哪个文件直接点名；概览自检与兼容卡片显示 游戏 / CSSharp / Metamod / 换肤 四项版本 |
| **部署自动补挂载点** | 「恢复完整模组」装完自动检查并补上 `gameinfo.gi` 的两行挂载，不用再手改 |

### v2.0.1 改了什么（界面层大改）

| 改动 | 说明 |
| --- | --- |
| **独立窗口，不再借助浏览器** | 原来启动后调系统默认浏览器（Edge）开 `http://127.0.0.1:8787/`；现在用 pywebview + Edge **WebView2 内核**开自己的窗口（标题带版本号、1480×940、最小 1080×680），任务栏是工作台图标，没有地址栏/标签页/前进后退 |
| **原理不变** | 还是本机 `127.0.0.1:8787` 上那一个 HTTP 服务，还是同一套 `web/` 前端；端口策略、单实例锁、开机自检、模组部署、换肤下发全都没动 |
| **关窗口即退出** | 点窗口右上角 ✕，或在页面点「退出」，服务一起停、进程退出。不会留下看不见的后台空壳 |
| **兜底与开关** | 机器没装 WebView2 / 窗口起不来 → 自动退回系统浏览器，功能不受影响；新增 `--no-browser`（只跑服务不开界面）与 `--no-window`（开界面但走浏览器，排查用） |
| 体积 | 76.1 MB → 80.4 MB（多了 WebView2 的 .NET 桥接与运行时 dll） |

### v1.0.5 修了什么

| 问题 | 原因 | 修复 |
| --- | --- | --- |
| **设置页永远停在「正在查询仓库…」，历史版本列表空白** | `renderSettings()` 在 `META` 还没拉到时就读 `META.frozen`，抛 `TypeError`，`checkUpdate()` 的 `await` 之后再没机会复位 `loading` | 关于区块改用 `META || {}` 容错；`checkUpdate()` 整体加 `try/finally`，无论渲染是否出错都复位 `loading` 并重绘；同时加并发保护，避免重复请求 |
| 设置页刷新时偶发「正在查询」字样残留 | 同上 | 同上 |
| 版本号 | — | 全链路升到 1.0.5 |

> 附带说明：v1.0.4 的 Release 附件里带的还是这个 bug，请用 v1.0.5。

### v1.0.4 改了什么

| 改动 | 说明 |
| --- | --- |
| **「启动游戏」搬到概览** | 按 Steam 的摆法做成页面顶部的主按钮（左侧显示当前模式 / 地图 / 难度 / 机器人数量与环境状态，右侧一整块 `▶ 启动游戏`）。底部命令栏只留「写入 cfg / 退出」，启动入口只有一个，不会点错 |
| **新增「设置」页** | 导航第 07 项，三块：外观（自动 / 浅色 / 深色）、版本（当前版本 + 检查更新 + 更新日志）、历史版本（从仓库 Release 列出可回退版本，一键下载对应 exe） |
| **版本更新 / 回退** | 读本仓库 `liangyangming18-cmd/cs_trainingpanel` 的 Release 列表，和 `APP_VERSION` 比对，标出「有新版本 / 已是最新 / 可回退」；下载链接走浏览器，替换同名 exe 即可，`state.json`、`ledger.json` 不用动 |
| **主题开关收进设置** | 顶栏那个三段小开关撤掉，避免和设置页里重复 |

### v1.0.3 修了什么

| 问题 | 原因 | 修复 |
| --- | --- | --- |
| **进游戏人机还是原版，一点没强化** | 写 cfg 时把 `exec xxx` 和后面的中文注释拼在了同一行（`exec my_bot_normal  // 机器人预设：…`），Source 引擎把整行当成注释，**所有机器人预设一条都没执行** | ① `exec` 单独成行、注释另起一行；② **预设内容直接内联进 `wb_match.cfg` / `gamemode_*_server.cfg`**（`preset_inline_lines()`），就算 exec 没跑，`bot_difficulty 5` / `custom_bot_difficulty 5` 也一定生效；③ 补 `sv_compute_per_bot_difficulty 1` |
| **换肤插件加载不上** | 装的是 CounterStrikeSharp 1.0.380，只支持到 CS2 1.41 | 升级到官方 **1.0.381**（2026-11-24 发布，`temporarily patch s2sdk`，为 1.42.0.1 适配），InventorySimulator 恢复加载 |
| **完整模组一启动就崩（20~30 秒）** | `BotHider 0.7.1` 在 CS2 1.42 上必崩，`tier0.dll+0xbc62c` / `counterstrikesharp.dll+0x2a896` | v2.4.1 起自动升级到 `0.7.2` 并保持启用；升级后不再崩，bot 名字/头像照常是真人的 |
| 装完插件后不知道到底适配没适配 | 兼容性判断只看日期 | 新增 `compat_report()`：直接读 CSSharp 的 `version.json` 比对 `>= 1.0.381`，标出「已适配 / 待适配」，并新增 **`/api/plugins/repair` 一键修复** |

### 仍然保留的能力

- **免插件强化模式**：只挂 `overrides/botprofile.vpk`（引擎虚拟文件系统直接读 `botprofile.db` + `scripts/ai` 行为树），不加载任何插件。**CS2 更新导致插件崩了，这条路径照样可用**，机器人手感/反应仍然按难度档位生效
- **启动崩溃看护 + 自动降级**：完整模组起不来时，点「启动」会自动切到免插件强化，不再让你对着闪退发呆
- **换肤受限时明确提示**：插件版本没跟上时，换肤页会直说原因并给出一键修复 / 检查更新
- **界面**：Windows 11 Fluent 风格；选项改完自动保存，按钮只剩「立刻写入 / 预览 / 启动」三种职责

## 界面

| 概览（深色） | 对局（深色） |
| --- | --- |
| ![概览](docs/preview-overview.png) | ![对局](docs/preview-match.png) |

| 换肤（浅色提示） | 清理 |
| --- | --- |
| ![换肤](docs/preview-skins.png) | ![清理](docs/preview-clean.png) |

---

## 一、启动

双击 **`CS2 Workbench v3.1.1.exe`**，大约 10–20 秒后弹出**程序自己的原生窗口**（不打开浏览器、不需要 WebView2、不依赖任何网络）。
> 首次启动会在 exe 同目录解出 `mods/`，所以比之后几次慢一点；窗口出现前请别重复双击。

- 单文件，不需要装 Python、不需要 WebView2、不需要浏览器；里面已经带了 Metamod / CounterStrikeSharp / 两套插件
- **界面是 Windows 原生控件**（Tk：按钮、开关、滑杆、表格都是系统控件），不是网页套壳：
  没有地址栏、没有 HTML、没有本地网页；后端逻辑和界面在同一个进程里直接调用
- **模组来源优先用你自己那份** `D://Klay//Downloads//CS2BotImprover`（你在 Panel.exe 里改的参数会直接生效）；找不到时才用 exe 内嵌的模组包，并解到 `mods/`（约 102 MB，只解一次）
- 运行时数据（`state.json`、`ledger.json`、`backup/`）也放在 exe 旁边；目录不可写时自动改用 `%LOCALAPPDATA%\CS2Workbench`
- 再双击一次不会起第二个进程：会直接把已经在跑的那个窗口提到前面
- **关窗口 = 退出**；想脱离窗口长期驻留（后台常驻、只保留换肤接口）用「部署 → 设为常驻运行」，它带 `--background` 启动
- 想从终端启动又不希望随终端关闭：`set WB_DETACH=1` 再运行，exe 会用 `DETACHED_PROCESS` + `CREATE_BREAKAWAY_FROM_JOB` 把自己重新拉成独立进程
- 只有换肤插件读库存那一步需要本机接口：`http://127.0.0.1:<端口>/api/equipped/v5/<steamid>.json`，只返回 JSON，不是网页

> 首次使用先看「部署」页：确认 CS2 目录 → 点「安装 / 更新模组」。

### 常驻运行（关掉任何宿主程序都不停）

「部署」页第 04 块，一次设置解决「关掉 WorkBuddy / 终端后服务就没了」：

| 按钮 | 做了什么 |
| --- | --- |
| **设为常驻运行** | ① 在 `%APPDATA%\…\Start Menu\Programs\Startup\` 放一个 `CS2 Workbench.lnk`（登录 Windows 自动启动，`--background` 静默）；② 立刻写 `launch.flags`，再用 `explorer.exe` 把 exe 拉起来 —— 新进程的父进程是 explorer，**脱离当前进程树**，随后接管端口（老进程自己退出） |
| **打开启动文件夹** | 直接看/删那个快捷方式，透明可控 |
| **取消常驻** | 删掉启动文件夹里的快捷方式，当前服务不受影响 |

不用 `schtasks` / 计划任务，不用管理员权限，也不会往系统里塞服务。判断是否真的独立了：

```powershell
Get-CimInstance Win32_Process -Filter "Name='CS2 Workbench v2.5.1.exe'" |
  Select-Object ProcessId, ParentProcessId
# 第一层父进程应该是 explorer.exe
```

### 桌面快捷方式（不打开工作台也能开人机局）

「部署」页第 03 块的 **创建桌面快捷方式** 会在桌面放一个 `CS2 人机对局.lnk`，内容是：

```
steam.exe -applaunch 730 -insecure -console -novid +exec wb_match.cfg +game_type 0 +game_mode 1 +map de_mirage
```

双击就带着强化 AI 和换肤进图，完全不需要工作台在跑（`-insecure` 已包含）。换地图/模式后回到工作台点一次「写入配置」再重新创建即可。

源码方式调试：`python server.py`。重新打包：`python tools/build_exe.py`（需要 `pip install pyinstaller pillow`）。

---

## 二、七个页面

| 页面 | 作用 |
| --- | --- |
| **概览** | 环境状态灯、运行模式切换、就绪检查清单 |
| **对局** | 游戏模式、地图、机器人数量与强度、回合规则、模板预设与机器人物品（直接同步进 `CS2BotImprover` 的 cfg）、附加启动参数；右上角可一键打开 `CS2BotImprover` 文件夹 |
| **换肤** | 皮肤来源切换（官网 / 本地）、从官网拉取、逐把武器挑皮肤 |
| **部署** | 指定 CS2 路径、安装/更新模组、一键自检并修复、恢复在线模式、打开目录 |
| **清理** | 一键删除模组、校验是否干净、重新导入 |
| **日志** | 每次操作的记录，排查时先看这里 |
| **设置** | 界面主题、版本更新与回退、仓库与目录信息 |

右上角的 `离线人机 / 中等` 是当前模式与难度；**「启动游戏」固定在概览页顶部**，底部条随时可以「写入 cfg」「退出」。

---

## 三、四种模式在改什么

模式切换的核心是 `game/csgo/gameinfo.gi` 里的 `SearchPaths`：

| 模式 | gameinfo | `-insecure` | 人机 AI | 换肤 |
| --- | --- | --- | --- | --- |
| 离线全功能 | 挂载 `csgo/overrides/botprofile.vpk` + `csgo/addons/metamod` | 需要 | 插件强化（最强） | 可用 |
| 强化人机（免插件） | **只**挂 `csgo/overrides/botprofile.vpk` | 需要 | botprofile 覆盖（反应/准度/行为树） | 不可用（要插件） |
| 仅换肤 | 只挂载 `csgo/addons/metamod` | 需要 | 原版（机器人插件被移到 `plugins_off/`） | 可用 |
| 在线原版 | 官方原样 | 不要 | 无 | 无 |

「离线全功能」和「强化人机（免插件）」都会把 `overrides/<难度>/botprofile.vpk` 复制成 `overrides/botprofile.vpk`，这就是低 / 中 / 高三个难度的真实来源。

### 为什么会有「免插件」这一档

`overrides/botprofile.vpk` 里装的是 `botprofile.db`（机器人属性表）和 `scripts/ai/{retakes,rush}/*` 行为树，引擎通过虚拟文件系统直接读取——**不需要 Metamod、不需要 CounterStrikeSharp**。所以游戏本体更新、插件全部失效时，这一档依然能让机器人的反应、准度和行为树回到强化档位。

插件的部分（战术配合、买枪逻辑、投掷物、服务器端换肤）绕不开 Metamod + CSSharp，只能等上游适配；工作台会在「运行时与兼容性」里说明，并提供「检查模组更新 → 恢复完整模组」。

**要打官方匹配，不要只用「恢复正常在线模式」——请到「清理」页点「一键删除全部模组文件」**，它会把整个 `addons/` 和 `overrides/` 移走，并把被模组覆盖过的 `cfg/gamemode_*.cfg` 从台账还原、把 `gameinfo.gi` 按字节写回 Valve 原件（官匹按哈希校验它，差一字节就会报「文件无签名」）。

---

## 四、对局配置怎么生效

### 4.1 直接写进插件的配置（不再只是工作台自己记）

「对局」页的模式、难度、预设、机器人物品、回合规则，会真正落到 **`D:\Klay\Downloads\CS2BotImprover`** 里的插件配置上，并且**同一个文件在模组目录和游戏目录两边保持一致**——你在 Panel.exe 里改的、在工作台改的，是同一份东西。

| 界面项 | 落到哪 |
| --- | --- |
| 机器人预设（常规强化 / 自由混战 / 冲锋 Rush） | `cfg/my_bot_normal_config.cfg`、`my_bot_ffa_config.cfg`、`my_bot_rush_config.cfg`，并由 `gamemode_<模式>_server.cfg` 里的 `exec` 决定加载哪个 |
| 难度（简单 / 中等 / 困难） | 复制 `overrides/<难度>/botprofile.vpk` → `overrides/botprofile.vpk` |
| 机器人物品 | 预设文件里的 `bot_loadout`（随机 / 全甲 / 全甲步枪 / 全甲狙击 / 全甲手枪） |
| 允许买雷、ECO 上限 | `bot_allow_grenades`、`bot_eco_limit` |
| 回合规则 | `mp_roundtime`、`mp_freezetime`、`mp_startmoney`、`mp_c4timer`、`mp_friendlyfire`、`bot_quota` |
| 瞄准 / 投掷物 | `bot_aim`、`bot_nades`（BotAimImprover / NadeSystem 读的就是这两个） |

写回是**逐行替换**：只动上表这些 cvar，其它行（`bot_randomizer`、`nav_*`、`alias` 那一大串、bind、你自己加的参数）原样保留，换行风格（CRLF）也保持一致。第一次改模组原文件前，会把它备份到 `CS2-Workbench/botcfg-backup/`。

### 4.2 工作台自己的 cfg

| 文件 | 时机 | 内容 |
| --- | --- | --- |
| `wb_match.cfg` | 启动时 `+exec wb_match.cfg` | 服务器名、回合规则、机器人、InventorySimulator 指向 |
| `gamemode_<模式>_server.cfg` | 每次加载地图后 | 先 `exec` 模组的预设，再压上工作台的设置 |
| `wb_inmatch.cfg` | 手动 `exec wb_inmatch` | `bot_aim` / `bot_nades`，进图后想改 AI 就执行它 |

### 4.3 自动自检（解决「关掉 exe 再打开就失效」）

换肤和强化人机真正依赖四样东西，任何一样被 CS2 校验 / 模组 Panel / 误操作改回去，进游戏就只剩原版 bot、没有皮肤。工作台现在在这四个时机会**自动检查并修复**：打开 exe、点「安装 / 更新模组」、点「启动 CS2」、手动点「一键自检并修复」。

| 检查项 | 修复动作 |
| --- | --- |
| `gameinfo.gi` 里没有 `csgo/addons/metamod` | 用模组自带模板重写（字节级还原） |
| `addons/metamod` 或 CounterStrikeSharp 核心缺失 | 从模组包重新部署 |
| `plugins/` 里少了机器人插件，或插件被挪进 `plugins_off/` | 挪回来 / 从包里补齐 |
| `overrides/botprofile.vpk` 与所选难度不一致或丢失 | 重新复制对应难度 |
| CounterStrikeSharp 版本低于模组要求（当前要求 `>= 1.0.381`） | 从模组包重新部署 1.0.381 核心；部署页给「一键修复」 |
| `BotHider` 还是旧版（< 0.7.2） | 自动升级到 0.7.2 并保持启用（旧版进图必崩，会把整包插件带下去） |

所以**关掉 exe、重开 exe，不会再出现「皮肤没了、bot 变回原版」**——开机那一下就会把上面四项补齐，日志里会写「环境自检已修复：…」。

启动命令等价于：

```
steam.exe -applaunch 730 -insecure -console -novid +exec wb_match.cfg +game_type 0 +game_mode 1 +map de_mirage
```

所以**请用工作台的「启动 CS2」按钮**，不要直接在 Steam 里点开始游戏（那样不会带 `-insecure` 和 cfg）。

---

## 五、换肤：直接吃 inventory.cstrike.app 的数据

「换肤」页顶部有皮肤来源开关，默认是**官网**：

| 来源 | 游戏读哪里 | 怎么改皮肤 |
| --- | --- | --- |
| inventory.cstrike.app | `invsim_url "https://inventory.cstrike.app"`，插件按 SteamID 拉你网站上保存的库存 | 在网站上改完，游戏里 `!ws` 刷新 |
| 本地工作台 | `invsim_url "http://127.0.0.1:<端口>"`，工作台按官方格式回库存，完全离线 | 在工作台里挑，保存后 `!ws` |

- **从官网拉取**：读 `https://inventory.cstrike.app/api/equipped/v5/<steamid>.json`，把网站上的武器 / 刀 / 手套 / 磨损 / 图案 / StatTrak / 改名全部映射到编辑界面，方便对照
- 网站数据是只读的（写回需要 Steam 登录态，工作台不做）；想改还是去网站改，或者点「另存为本地库存」把当前内容转成本地来源再编辑
- 拉取到的库存会缓存成 `siteCache`，概览页会显示「皮肤源 inventory.cstrike.app · HH:MM:SS 同步」

返回的数据就是插件定义的 `EquippedV5Response`：

```json
{
  "agents": {}, "collectible": null, "graffiti": null, "loadout": null,
  "musicKit": null, "pet": null,
  "knives": { "2": { "def": 515, "paint": 619, "wear": 0.0, "nametag": "M00N" } },
  "gloves": { "2": { "def": 5030, "paint": 10045, "wear": 0.06 } },
  "tWeapons":  { "7": { "def": 7, "paint": 456, "wear": 0.0, "seed": 531 } },
  "ctWeapons": { "7": { "def": 7, "paint": 282, "wear": 0.15 } }
}
```

- `2` = 匪徒（T），`3` = 警察（CT）
- `paint` 是 paintKit 编号，插件直接用，所以**编号才是生效值**，界面上显示的名字只是标注
- 用官网来源时需要联网；断网训练就切「本地工作台」

> **为什么本地来源不用 `inventories.json`？**
> 插件在加载瞬间就会读这个文件，而 CS2 客户端此时全局变量还没初始化，
> `Utilities.GetPlayers()` 会抛 `Global Variables not initialized yet`，
> 直接导致 InventorySimulator 加载失败。改走本地 HTTP 接口绕开了这个问题，
> 也顺带支持了 `!ws` 热刷新。

---

## 六、清理 / 重新导入（在线游玩前必看）

「清理」页干两件事：

**一键删除全部模组文件**

1. 删除 `addons/metamod`、`addons/counterstrikesharp`、`overrides/`、`backup/`
2. 顺手清掉插件运行时自建的 `addons/BotController`、`addons/BotHider`、`addons/BotVision`（logs / config.json / gamedata.json）
3. 删除 `cfg/wb_match.cfg`、`cfg/wb_inmatch.cfg`、`cfg/gamemode_*_server.cfg`
4. 把被模组覆盖过的本体文件（`cfg/gamemode_*.cfg` 等）从台账备份还原
5. 把 `gameinfo.gi` **按字节写回 Valve 原件**（`data/gameinfo/<build>.gi`），并告诉你是否与原件逐字节一致
6. 清理空目录，最后给出「还剩下什么」

删完如果结果里提示「没能比对到官方原件」，或者进官匹仍弹「游戏文件无签名或签名无效」，点同页的：

- **修复官匹（写回官方文件）** —— 比对并写回原件，顺手清插件运行目录（`POST /api/online/repair`）
- **Steam 校验 CS2 文件** —— 触发 `steam://validate/730`，让 Steam 重下一份 `gameinfo.gi`（`POST /api/steam/validate`）

**重新导入模组**：按台账重新写入全部文件，并切回「离线人机」，随时可以再练。

安全设计：

- 所有操作都在 `ledger.json` 里有记录，只删自己写进去的东西；`pak01_*.vpk`、`bin/`、`maps/` 这些本体文件不碰
- 删除前会二次确认；执行前建议先退出 CS2
- 「校验是否干净」会检查 `gameinfo.gi` 是否还挂着 metamod / overrides、**是否与官方原件逐字节一致**，以及 `addons` / `overrides` / `wb_*.cfg` / 插件运行目录是否还在
- **官匹（VAC）会按哈希校验 `gameinfo.gi`**：只要和当前 build 的原件差一个字节，就会报「游戏文件无签名或签名无效」。所以还原必须用 Valve 原件，不能用模组模板
- 万一还有残留或哈希对不上：点「Steam 校验 CS2 文件」，或 Steam 右键 CS2 →「属性」→「已安装文件」→「验证文件完整性」

> **VAC 说明**：这些模组必须配 `-insecure` 才能用，而 `-insecure` 会关闭 VAC 并禁止官方匹配。想在官匹正常游玩，请先执行「一键删除全部模组文件」，并确认 Steam 启动项里没有 `-insecure`。

---

## 七、常见问题

**皮肤不生效？**
1. 确认 `SteamID64` 和你当前登录的账号一致（工作台会自动读取 `loginusers.vdf` 里的 AutoLogin 账号）
2. 官网来源要先在网站上保存过库存；点「从官网拉取」能看到东西才说明账号对得上
3. 保存后在游戏内按 `!ws` 刷新；换图 / 重进服务器也会重新拉取
4. 本地来源时，工作台要一直开着——插件是向本机工作台要库存的
5. 当前模式必须是「离线人机 / 仅换肤」

**机器人没有变强？（v1.0.3 已修根因，若仍遇到按这个顺序查）**
1. 打开 `game/csgo/cfg/gamemode_<模式>_server.cfg`，确认 `exec my_bot_normal` 这行**后面没有跟中文注释**——v1.0.3 之前这条被拼成 `exec my_bot_normal  // 机器人预设：…`，整行会被引擎当注释跳过，机器人才一点没变强
2. 概览页「gameinfo 已挂载 addons」必须是 ✓（免插件模式下只需要 `overrides` 那一行）
3. 对局页难度只影响 `overrides/botprofile.vpk`；AI 行为来自插件，插件加载成功才是强化版
4. 进图后手动执行一次 `exec wb_inmatch`，看控制台有没有 `bot_aim` / `bot_nades` 的回显

**CS2 起不来 / 进图报错？**
- 部署页确认 `CounterStrikeSharp 核心`、`Metamod`、`gamedata` 全部为 ✓
- 更新游戏后模组可能失效，重新点「安装 / 更新模组」
- 需要 .NET 运行时随 CSSharp 一起分发，无需额外安装

**装回模组后 CS2 直接闪退（v1.0.2 起有看护，v1.0.3 起不会再崩）**

这是「游戏更新跑在模组前面」的典型现象：CS2 每次大版本更新都会改引擎内部结构，Metamod / CounterStrikeSharp / BotController 这些二进制插件必须等作者重新适配（`CS2-Bot-Improver` 的 issue 里每次更新都会有一批同样的报告）。

工作台现在的做法：

1. **对局页顶部有「模组兼容性」**：读出 `game/csgo/steam.inf` 的游戏版本（如 `1.42.0.1（2026-11-23）`）和模组二进制的构建日期（如 `2026-11-21`），游戏比模组新就直接标「待适配」
2. **启动看护**：点「启动」后后台盯 3 分钟，一旦 CS2 在启动阶段崩掉，会从 Windows 事件日志里读出错模块（例如 `tier0.dll 0xc0000005`）记进状态
3. **自动隔离**：确认崩溃后自动把 `gameinfo.gi` 里的 metamod 挂载摘掉（**模组文件一个都不删**），于是游戏立刻回到「能正常进」的原版状态，面板上标「不兼容 / 已自动隔离」
4. **原版启动**：一键摘挂载 + 直接开局，练枪、打原版人机随时可用
5. **恢复模组挂载**：上游适配后（或你自己换了新版本模组）一键装回，顺手跑一遍自检
6. **检查模组更新**：直接查 GitHub 最新 release，告诉你本地模组日期和上游发布日期的差距

**v1.0.3 的额外处理（针对 1.42.0.1 + CSSharp 1.0.381）**

- `BotHider` 才是那个会崩的：它是给 bot 换真人名字 / SteamID / 头像与计分板徽章的插件，`0.7.1` 在 CS2 1.42（2026-11-23 之后）上稳定复现：进图后 16~24 秒崩在 `tier0.dll+0xbc62c`（`0xc0000005`），有时记成 `counterstrikesharp.dll+0x2a896`（`0xc0000409`）
- v2.4.1 起换成 `0.7.2`（上游专门修这个进图崩溃的版本），安装 / 自检 / 一键修复会自动升级并保持启用；实测同一套插件连跑 5 分钟（进图、bot 交战）不再崩
- 之前的做法是把它禁用（`BotHider.vdf` → `.disabled`、`BotHiderImpl` → `.off`），代价是 bot 名字退回「机器人 1/2/3」、头像变默认图标 —— 这正是 v2.4.1 要修的现象
- `BotController` + `BotVision` + `BotAimImprover` + `Smarter-Bot` + `InventorySimulator` 保留，实测连续跑 85~100 秒无崩溃，日志里能看到 10 个插件全部加载
- 你的 `CS2BotImprover` 原包不会被改坏：禁用动作只动 `game/csgo/addons/` 里的副本

> 崩溃信息会写进「日志」页，方便把 `错误模块 + 偏移` 直接贴给模组作者。

**点「一键删除」没反应？**
- 先关掉 CS2（文件被占用时删不掉）
- 看「日志」页的错误行，通常是权限问题（用管理员身份运行 exe）

**端口被占用？**
- 工作台会自动在 8787–8799 之间找空端口，取页面地址为准

---

## 八、目录结构

```
CS2-Workbench/
├─ CS2 Workbench v3.1.1.exe   双击即用（自带原生界面 / data / 模组包）
├─ start.bat              备用启动（有 exe 就调 exe，否则跑源码）
├─ server.py              全部业务逻辑（标准库，无依赖；含给插件用的 JSON 接口）
├─ wbui/                  原生界面（Tk）：app.py + widgets.py + pages/ 七个页面
├─ state.json             运行状态（模式、难度、对局参数、库存模型、官网缓存）
├─ ledger.json            部署台账（新建 / 改写的文件 + 备份位置）
├─ ledger/files/          被改写文件的原始副本，还原时用
├─ backup/                原始 gameinfo.gi、旧版 CSSharp 核心备份
├─ botcfg-backup/         改模组原文件前的配置备份（cssharp-1.0.380-live 等）
├─ exports/               导出的 inventories.json（给专用服务器用）
├─ data/catalog.json      武器 / 刀 / 手套 目录
├─ tools/build_catalog.py 重新生成皮肤目录
├─ tools/build_exe.py     打 exe（含图标、模组包）
└─ tools/                 打包 / 皮肤目录 / 发布脚本
```

想给某个皮肤补中文名，改 `tools/build_catalog.py` 里的 `PAINT_NAMES`，再执行：

```
python tools/build_catalog.py
```

---

## 九、版本仓库与发布

- 仓库：<https://github.com/liangyangming18-cmd/cs_trainingpanel>
- 每个版本一个 tag（`v1.0.1` … `v3.1.1`），Release 里放该版本的 `CS2 Workbench vX.Y.Z.exe`
- GitHub 会把附件名里的空格换成点（下载到的是 `CS2.Workbench.v3.1.1.exe`），改回原名或直接用都能跑
- 设置页的「检查更新 / 历史版本回退」读的就是这些 Release：比 `APP_VERSION` 新就提示更新，比它旧就标「可回退」；点「升级 / 回退并安装」会直接下载 exe、替换自身并重启，不用手动拷文件

改完代码一条命令发布（打包 + 提交 + 打 tag + 推送 + 传 Release 附件）：

```bat
set GITHUB_TOKEN=ghp_xxxxxxxx
python tools\publish.py
```

只提交不打包：`python tools\publish.py --no-build`；只看流程不执行：`--dry-run`。

仓库里**只放源码**（`.gitignore` 排除了 exe、build、mods、state.json、ledger.json、backup），
所以克隆下来很小；要 exe 去 Release 下。

---

## 十、注意

- 这些模组只在**本地 / 私有服务器**上合法使用，`-insecure` 会关闭 VAC；带模组去连官方匹配既连不上也不安全。
- 模组文件版权归各自作者所有（Bot-Improver 为 AGPL-3.0，InventorySimulator 为 MIT），本工作台只做整合与配置管理。
