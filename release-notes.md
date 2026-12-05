## v2.4.2 — 删完模组进不了官匹（游戏文件无签名）已修

一句话：`一键删除全部模组文件` 写回的 `gameinfo.gi` 是模组自带模板，比 Valve 原件
多一行 `cl_interp_parallel`（30 字节）。VAC 按哈希校验它，于是「模组删干净了，
官匹还是进不去」。这版改成按 build 归档、按字节还原。

### 1) 现场

```
系统检测到您的一些游戏文件无签名或签名无效。
您将无法加入 VAC 安全服务器。
```

| 项 | 实测值 |
| --- | --- |
| 模组 `backup/Online/gameinfo.gi` | 26610 字节 `sha256 22811f39…` |
| Valve 原件（build 2000951） | 26580 字节 `sha256 02e72922…` |
| 差异 | 只有一行 `"cl_interp_parallel" "1"` |
| 处置 | Steam 校验删掉该文件并重下 → 官匹立即恢复 |

另外 `addons/BotController`、`addons/BotHider`、`addons/BotVision` 是插件运行时
自建目录（logs/config.json/gamedata.json），不在台账里，所以「删除全部」后还在。

### 2) 改了什么

- **官方原件归档**：`data/gameinfo/<ClientVersion>.gi`，打包内已带 build 2000951。
- **按字节还原**：`uninstall` 直接写回归档原件；模式切换改成在原件上增删两条挂载行，
  CRLF 保留，增删严格对称（四种模式删掉挂载后均逐字节等于原件）。
- **防污染**：与模组模板相同的「干净」文件不收进归档，避免旧版残留被当成官方。
- **新入口**：部署页「修复官匹（写回官方文件）」`POST /api/online/repair`、
  「Steam 校验 CS2 文件」`POST /api/steam/validate`（`steam://validate/730`）。
- **漏删补齐**：`BotController` / `BotHider` / `BotVision` 等运行时目录一并清掉。
- **写文件方式**：新增 `Ledger.put_bytes`，避免文本写把 CRLF 归一成 LF 后哈希变化。
- **自检**：`health` 增加 `buildId / gameinfoClean / gameinfoExact / gameinfoSource /
  modResidue`；「校验是否干净」增加官匹哈希比对。

### 3) 实测

| 场景 | 结果 |
| --- | --- |
| 带挂载 → 一键删除 | gameinfo 与原件逐字节一致，addons/overrides 清空，残留 0 |
| 无归档 + 旧模板 | 判为「未比对」，提示 Steam 校验，且不写入归档缓存 |
| online / boost / skin / withbots | 删掉两条挂载后 `== 原件`，均为 True |

### 下载

- `CS2.Workbench.v2.4.2.exe`（单文件，双击即用）
- 已装旧版：设置 → 历史版本 / 回退 → 「升级并安装」

## v2.4.1 — 换肤 / 强化人机恢复；bot 名字与头像回到真人

一句话：`BotHider 0.7.1` 在 CS2 1.42 上必崩，崩一次工作台就把整套插件隔离掉，
于是换不了肤、人机没强化、bot 名字退回「机器人 1/2/3」。这版把这一串一起解决。

### 1) 根因链路

| 环节 | 发生了什么 |
| --- | --- |
| 崩溃源 | BotHider 0.7.1 进图后约 20s 崩溃：`tier0.dll+0xbc62c`（0xc0000005）/ `counterstrikesharp.dll+0x2a896`（0xc0000409） |
| 连带 | 旧守卫把 `gameinfo.gi` 换成「在线原版」模板，连 `overrides/botprofile.vpk` 一起摘掉并长期保留 |
| 现象 | 换肤插件不加载（没皮肤）、强化 AI 插件不加载（原版人机）、botprofile 覆盖丢失（bot 名字变「机器人 xxx」、头像默认图标） |

BotHider 的作用就是把 bot 的 persona name / SteamID 换成 `bot_info.json` 里的真选手，
客户端再按 SteamID 取头像——也就是「头像和名字和真人一致」这件事本身。

### 2) 改了什么

- **BotHider 0.7.1 → 0.7.2**（上游 2026-11-24 修的正是"进图崩溃"）。安装、自检、
  一键修复都会读 dll 里的版本号，低于 0.7.2 就升级并把 `.disabled` / `.off` 改回启用。
- **崩溃守卫不再一崩就判死刑**：第 1 次崩溃只记日志、保留模组；连续 2 次崩在同一
  模块同一偏移才降级；成功进图（活过 150 秒）计数清零。
- **降级也不丢 botprofile**：隔离用的模板保留 `csgo/overrides/botprofile.vpk`，
  只摘 `addons/metamod`。真降级时 bot 的难度与名字来源仍在，只是没有换肤与插件级 AI。
- **「仅换肤」模式自检**不再把刻意停用的机器人插件搬回来。
- 兼容面板新增「真人身份 x.y.z」，BotHider 缺失或过旧时亮黄并给出修复入口。

### 3) 实测

| 组合 | 结果 |
| --- | --- |
| 仅 InventorySimulator | 5 分钟无崩溃，换肤可用 |
| +BotAI / BotBuy / BotState / BotControllerImpl | 3 分钟无崩溃，41/41 补丁全打上 |
| +BotRandomizer / +BotAimImprover / 全量（不含 BotHider） | 各 2~5 分钟无崩溃，bot 正常交战 |
| 全量 + BotHider **0.7.1** | 16~19 秒必崩（`tier0.dll+0xbc62c`） |
| 全量 + BotHider **0.7.2** | 连续 5 分钟无崩溃 |
| 隔离逻辑 | suspend 后 `gameinfo.gi` 仍有 `overrides/botprofile.vpk`、无 `addons/metamod`，模式落到「免插件强化」 |

### 下载

- `CS2.Workbench.v2.4.1.exe`（单文件，双击即用）
- 已装旧版：设置 → 历史版本 / 回退 → 「升级并安装」
