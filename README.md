# boss-job-radar-skill

[![Live Demo](https://img.shields.io/badge/Live%20Demo-%E4%BA%A4%E4%BA%92%E5%B1%95%E7%A4%BA%E9%A1%B5-2563eb.svg)](https://zyh1901519038-ops.github.io/boss-job-radar-skill/)
[![PRD](https://img.shields.io/badge/PRD-%E4%B8%AD%E6%96%87%E9%9C%80%E6%B1%82%E6%96%87%E6%A1%A3-0f172a.svg)](README_PRD.md)
[![CI](https://github.com/zyh1901519038-ops/boss-job-radar-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/zyh1901519038-ops/boss-job-radar-skill/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> **在线交互演练台**：[https://zyh1901519038-ops.github.io/boss-job-radar-skill/](https://zyh1901519038-ops.github.io/boss-job-radar-skill/) ｜ **正式中文需求文档**：[README_PRD.md](README_PRD.md)

面向 **Orca / Antigravity / Claude Code / Codex** 等 AI Coding Agent 的独立开源 **BOSS 直聘岗位雷达 Agent Skill**。

无需启动 Web 后端、数据库服务或前端构建——只用一条 CLI 命令或一句自然语言，即可完成 **岗位采集 → 图标字体薪资解码 → 12 薪口径标准化 → SQLite 历史去重与今日新增打标 → Markdown / JSON / CSV 结构化输出**。

> 如果你需要完整的桌面端 / Web 可视化看板与内置定时调度界面，欢迎查看同源完整项目：[boss-job-radar](https://github.com/zyh1901519038-ops/boss-job-radar)。

---

## 核心特性

- **完全自包含，极简依赖**：仅依赖 `httpx`、`pydantic`、`playwright`、`patchright`，无 FastAPI / uvicorn / APScheduler / 前端依赖。
- **接口直连优先 + 浏览器兜底**：优先复用 `.session.json` 直连搜索接口，失败时自动降级为 `patchright`（或 `playwright`）复用本机 Chrome / Edge 浏览器采集，支持卡片优先判定、温和滚动分页与风控冷却。
- **薪资图标字体解码 + 12 薪标准化**：自动还原网页端私有区图标字体薪资并做语法校验（乱码自动置空），将月薪、多薪（13~36 薪）、年薪（W/万）、日薪（按 22 个工作日）统一折算为 12 薪口径的 `K/月`。
- **零 API Key 规则清洗 + 可选 LLM 增强**：默认零成本规则引擎提炼 3 项核心技能与 25 字中文摘要；配置 `OPENAI_API_KEY` 后自动切换为 OpenAI 兼容大模型增强。
- **全国 122 城真实编码 + 区县自动回退**：内置「全国」及 121 座主要城市编码，输入任意自定义区县时自动回退全国编码并拼入关键词联合检索。
- **SQLite 历史去重与今日新增打标**：保留首次发现时间，精准标记 `🆕 今日新增`，支持离线二次筛选与导出。
- **开箱即用的 `--demo` 离线体验**：内置 6 条脱敏演示样本，无需登录、无需外网即可一键验证完整流水线。

---

## 一键安装为 Agent Skill

### 方式一：使用 `npx skills`（推荐）

```bash
npx skills add zyh1901519038-ops/boss-job-radar-skill
```

### 方式二：手动复制到对应 Agent 的 Skills 目录

将本仓库中的 `skills/boss-job-radar/` 目录复制到你使用的 Agent 目录即可：

- **通用 `.agents` 规范（Orca / Codex 等）**：`<你的项目>/.agents/skills/boss-job-radar/` 或 `~/.agents/skills/boss-job-radar/`
- **Claude Code**：`~/.claude/skills/boss-job-radar/`
- **Orca 全局目录**：`<Orca 数据目录>/skills/boss-job-radar/`

安装后，运行依赖安装：

```bash
pip install -r requirements.txt
```

---

## CLI 快速上手

所有子命令均支持直接运行，无需设置 `PYTHONPATH`：

### 1. 零配置离线体验（`--demo`）

```bash
python skills/boss-job-radar/scripts/boss_radar.py collect --demo --format markdown
```

### 2. 检查登录态与首次扫码登录

```bash
# 检查本地登录态（退出码：0 有效 / 1 过期 / 2 跳过）
python skills/boss-job-radar/scripts/boss_radar.py check-session

# 弹出本机 Chrome/Edge 窗口，手动扫码登录并写入 .session.json
python skills/boss-job-radar/scripts/boss_radar.py login
```

### 3. 实时采集并输出 Markdown / JSON / CSV

```bash
# 采集全国「AI 应用」岗位（默认前 30 条，Markdown 表格输出）
python skills/boss-job-radar/scripts/boss_radar.py collect --city 全国 --keyword "AI 应用" --limit 30 --format markdown

# 采集指定城市并输出 JSON
python skills/boss-job-radar/scripts/boss_radar.py collect --city 杭州 --keyword "Agent 开发" --limit 20 --format json
```

### 4. 查询本地历史库、筛选与导出

```bash
# 仅查看今日新增、标准月薪 >= 20K 且包含 Python 技能的岗位，按薪资降序排列
python skills/boss-job-radar/scripts/boss_radar.py list --only-new --min-salary 20 --skill Python --sort salary_desc

# 导出为 CSV 文件
python skills/boss-job-radar/scripts/boss_radar.py export --format csv --output boss_jobs.csv --only-new

# 查询内置全国 122 城编码
python skills/boss-job-radar/scripts/boss_radar.py cities --query 南京
```

---

## 在 Agent 中使用示例

安装 Skill 后，直接在 **Orca / Codex / Claude Code** 对话框中用自然语言触发：

- 「帮我用 boss-job-radar 查一下上海最新的 AI 应用岗位，按 12 薪折算后输出 Markdown 表格，标出今日新增。」
- 「检查一下我本地的 BOSS 登录态有没有过期，如果没过期就抓 20 条深圳大模型应用岗位。」
- 「从本地历史岗位库里筛选今日新增、月薪 25K 以上、包含 RAG 或 Agent 技能的岗位，导出为 CSV。」
- 「帮我配置一个每日上午 9 点的定时任务，拉取杭州 AI 产品经理的新增岗位并推送给我。」

---

## 环境变量配置

| 变量名 | 默认值 | 说明 |
| --- | --- | --- |
| `BOSS_SKILL_DATA_DIR` | `~/.boss-job-radar-skill` | 数据存储目录（含 `jobs.db`、`.session.json`、`browser_profile/`、`.tmp/`） |
| `BOSS_SOURCE` | `auto` | 采集模式：`auto`（接口优先，失败回退浏览器）/ `api` / `browser` |
| `BOSS_DIRECT` | `true` | 浏览器模式默认直连，绕开本地系统代理共享出口 |
| `BOSS_PROXY` | 空 | 自定义代理地址（如 `http://user:pass@host:port`），可选配合 `BOSS_PROXY_SESSION` |
| `BOSS_SESSION_TTL` | `900` | `.session.json` 会话缓存复用有效期（秒） |
| `BOSS_COOLDOWN_SECONDS` | `1800` | 触发安全验证后的冷却时长（秒） |
| `BOSS_HEADLESS` | `false` | 浏览器兜底路径是否无头运行 |
| `BOSS_LOGIN_WAIT` | `300` | `login` 子命令等待手动扫码的最长秒数 |
| `OPENAI_API_KEY` | 空 | 可选 OpenAI 兼容 API Key；不配置时自动降级为规则引擎 |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | 可选 OpenAI 兼容接口地址 |
| `OPENAI_MODEL` | `gpt-4o-mini` | 可选清洗模型名称 |

---

## 开发与测试

```bash
pip install -r requirements.txt
pip install pytest ruff

ruff check skills tests
pytest -v
```

---

## 相关项目

- 完整 Web 可视化看板版本：[zyh1901519038-ops/boss-job-radar](https://github.com/zyh1901519038-ops/boss-job-radar)

---

## 合规与免责声明

1. 本项目仅用于个人求职信息整理、学习交流与招聘市场公开信息研究，禁止用于高并发抓取、数据转售或任何违反目标平台服务条款的用途。
2. 本项目**不提供任何绕过验证码、滑块或风控挑战的能力**；所有登录与安全验证均须由用户本人在可见浏览器窗口中手动完成。
3. 使用者应自行控制采集频率，并妥善保管本地登录会话文件（`.session.json` 与 `browser_profile/`），切勿泄露或上传至公开仓库。
4. 本项目按 MIT 协议开源，不对目标网站接口或页面结构变更导致的不可用承担任何责任。
