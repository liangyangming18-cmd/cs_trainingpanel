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
