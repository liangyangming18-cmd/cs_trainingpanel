## v2.2.1 — 模组包升到 CS2BotImprover v1.4.10，对局页改为只读镜像

### 模组包升级（`D:\Klay\Downloads\CS2BotImprover`）

按上游 [v1.4.10](https://github.com/ed0ard/CS2-Bot-Improver/releases/tag/v1.4.10) 整包更新，保留本地更新的运行时：

| 组件 | 变化 |
| --- | --- |
| Panel.exe | 1.4.9 → **1.4.10** |
| 强化人机插件组 | BotController / BotVision / BotAimImprover / BotBuy / BotState / BotAI / BotRandomizer / NadeSystem / RoundDamageRecap 全部换成 1.4.10 |
| cfg / overrides | 预设与 botprofile 覆盖按 1.4.10 重铺，带入 Rush / Retake / DM / Casual / Armsrace 的新支持 |
| Metamod | 保留 **2.0.0.1494**（上游自带 1491，不降级） |
| CounterStrikeSharp | 保留 **1.0.381**（与上游核心同哈希） |
| InventorySimulator | 保留 **3.8.3**（上游包不含换肤插件） |
| BotHider | 继续 `.disabled`：1.42 上会崩在 `tier0.dll+0xbc62c`，不影响强化人机 |

### 对局页：只读镜像

- 所有来自 CS2BotImprover 的数值只解析、只展示，**工作台不再写入或覆盖模组的任何文件**
- 按游戏真实执行顺序合并：`bot_buy.cfg` → `gamemode_<mode>.cfg` → `_offline` 变体 → `my_bot_<preset>_config.cfg`
- 难度档位用 `overrides/botprofile.vpk` 与 High/Medium/Low 哈希比对得出，显示的是包里真正生效的那一档
- 在 Panel.exe 或 cfg 里改完，回工作台点「刷新读取」即可看到最新值；启动前也会重新读一遍
- 移除「写入插件配置 / 从插件读取」，`POST /api/botcfg` 返回只读错误
- 可编辑的只剩启动参数：模式、地图、附加参数、直接进图、应用 AI 设置

### 验证

- 改包内 `bot_quota` 10→7，接口与页面立刻显示 7；恢复后回到 10
- 调 `/api/match` 与 `/api/botcfg` 后，包内 30+ 个 cfg / config.json 的哈希与 mtime 全部未变
- 单文件 exe 冒烟：`app 2.2.1 / frozen True / mode offline / compat ok`

### 下载

`CS2.Workbench.v2.2.1.exe`（GitHub 会把附件名里的空格换成点，改回原名或直接用都能跑）
