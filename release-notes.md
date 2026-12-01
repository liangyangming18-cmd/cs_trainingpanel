## v2.2.2 — 对局页内嵌 CS2BotImprover 设置，取消只读镜像

v2.2.1 的对局页只能看不能改，改任何一项都要切到 Panel.exe，实际不可用。v2.2.2 把模组面板的能力搬进工作台，并直接写回模组包。

### 能改什么

| 分类 | 控件 |
| --- | --- |
| 机器人 | 难度档位（Low / Medium / High）、瞄准习惯（锁头 / 混合 / 锁身）、投掷物（禁用 / 少量 / 正常 / 更多 / 狂丢）、机器人数量 0–10 |
| 回合规则 | 回合时长 0.5–3 分钟、冻结 0–15 秒、起始金钱 0–16000、C4 30–60 秒、友军伤害、直接进图、应用 AI 设置 |
| 强化预设 | 常规强化 / 自由混战 / 冲锋 Rush、机器人物品（随机 / 全甲 / 全甲步枪 / 全甲狙击 / 全甲手枪）、ECO 上限、允许机器人买雷 |
| 启动 | 模式、地图、附加启动参数 |

改完 0.4 秒自动写盘；顶栏仍有「从模组重新读取」，在 Panel.exe 里改完可以读回来。

### 写回哪些文件

- `CS2BotImprover\cfg\my_bot_<预设>_config.cfg`：只改工作台接管的 cvar，其余行原样保留
- `CS2BotImprover\cfg\gamemode_<模式>.cfg` 与 `_offline` 变体：把 `exec my_bot_*` 指针改成当前预设
- `CS2BotImprover\overrides\botprofile.vpk`：切难度时按 `overrides\<档>\botprofile.vpk` 覆盖
- `game\csgo\cfg` 与 `game\csgo\overrides`：同步一份，运行时加载的就是这套
- 首次改动前备份到 `botcfg-backup\`

### 接口

- `POST /api/botcfg` 恢复写入：`action: "write"` 写全套（预设 + 指针 + 难度 + 游戏 cfg），`action: "read"` 反向读取
- `POST /api/difficulty` 现在同时改模组包与游戏目录的 `botprofile.vpk`（以前只改游戏目录，会被下次部署覆盖回去）
- `POST /api/match` 也会顺手同步模组预设；`/api/state` 继续从模组现读真实值
- `botpkg.readonly = false`、`botpkg.writable = true`

### 实测

- 写入 `bot_quota 8 / mp_roundtime 2.5 / freeze 5 / startmoney 1200 / c4 45 / eco 3200 / 全甲步枪 / 买雷开`，模组包与游戏 cfg 双份更新，读回一致
- 难度切 High：模组包与游戏目录 vpk 同哈希（134,263 字节）
- 预设切 Rush：模组包 + 游戏目录共 4 份 gamemode cfg 的 exec 指针全部改对
- 页面点预设 → 自动保存生效，同步状态显示「已写回模组包（时间 · N 个文件）」
- 测试后已恢复模组包与游戏 cfg 原值，哈希与测试前一致

### 下载

`CS2.Workbench.v2.2.2.exe`（GitHub 会把附件名里的空格换成点，改回原名或直接用都能跑）
