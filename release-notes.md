## v2.1.1 — 跟进 CS2 2026-11-30 更新，换肤与强化人机恢复

这次 CS2 更新后换肤和强化人机一起失效，根因不在插件本身，而是游戏更新动了三处：

| 被改坏的地方 | 后果 |
| --- | --- |
| `gameinfo.gi` 换回官方版，`csgo/addons/metamod` 挂载行消失 | Metamod 不加载，所有插件形同不存在 |
| `addons/counterstrikesharp` 下的二进制被清空 | 只剩空目录，CounterStrikeSharp 主程序与 API 都没了 |
| 旧版 Metamod 钩不住新版 `server.dll` | 即使挂上也会闪退或签名失效 |

### 组件升级

- **Metamod** `2.0.0-dev+1490 → 2.0.0.1494`（对应本次游戏更新）
- **CounterStrikeSharp** `1.0.381`（补齐 `bin / api / shared / dotnet / lang / source` 全套运行时）
- **InventorySimulator** `3.5.2 → 3.8.3`（换肤插件本体 + 签名库）
- 强化人机插件组原样保留，BotHider 继续禁用

### 工作台改动

- **「更新换肤与插件」升级成整套复原**：CSS 核心（含 dotnet 运行时）→ Metamod 二进制 → 挂载 vdf → `gameinfo.gi` 挂载点 → 换肤插件与签名库；大小相同即跳过，`configs` 与库存配置不动
- **兼容体检更细**：分别识别「运行时缺文件（点名哪个）/ 挂载点丢失 / Metamod 偏旧 / 换肤插件非最新」；概览自检与兼容卡片显示 游戏 / CSSharp / Metamod / 换肤 四项版本
- **部署自动补挂载点**：「恢复完整模组」装完自动检查并补上 `gameinfo.gi` 的两行挂载
- **模式与实际挂载同步**：修复后按 gameinfo 实际内容回写运行模式，不再出现「界面写着在线原版、实际挂着 Metamod」

### 实测

- 游戏 `1.42.0.1`（build `27045800`）
- 三条故障路径逐一验证：删挂载点 → 报「Metamod 未挂载」→ 修复补回；删 `counterstrikesharp.dll` → 报「插件运行时不完整」→ 修复补回；换回 3.5.2 旧 dll → 报「换肤可升 3.8.3」→ 修复同步
- 修复后兼容卡片显示「已适配 CS2 1.42.0.1」，CSS 1.0.381 / Metamod 2.0.0-dev+1494 / 换肤 3.8.3 全部就位

### 下载

- `CS2.Workbench.v2.1.1.exe`（80.4 MB，单文件，双击即用）
- GitHub 会把附件名空格换成点，下载后改回 `CS2 Workbench v2.1.1.exe` 或直接用都可以
