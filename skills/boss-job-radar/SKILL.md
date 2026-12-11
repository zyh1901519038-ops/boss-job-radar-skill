---
name: boss-job-radar
description: >
  采集、清洗并持续监控 BOSS 直聘（zhipin.com）招聘岗位清单。当用户需要获取指定城市与关键词的 BOSS 直聘职位列表、
  按 12 薪口径标准化对比薪资、提炼岗位核心技能、标记今日新增岗位、从本地历史库筛选/导出招聘表格，或配置每日定时岗位监控推送时触发。
  Fetch, normalize, deduplicate, and monitor BOSS Zhipin job listings by city and keyword, exporting structured Markdown/JSON/CSV reports.
---

# BOSS 直聘岗位雷达（boss-job-radar）

本 Skill 提供完全自包含的 BOSS 直聘岗位采集、12 薪标准化清洗、SQLite 历史去重打标与多格式输出能力。支持接口直连优先、本机 Chrome/Edge 浏览器兜底与离线 `--demo` 演示模式。

> [!IMPORTANT]
> 所有脚本均位于本 Skill 目录下的 `scripts/` 中，可直接运行，无需手动设置 `PYTHONPATH`。以下命令默认以当前 Skill 目录为工作目录（若从仓库根目录执行，请将 `scripts/boss_radar.py` 替换为 `skills/boss-job-radar/scripts/boss_radar.py`）。

---

## 执行流程

### 1. 首次环境准备

检查 Python 环境（建议 Python 3.11+）是否已安装轻量依赖：

```bash
pip install -r requirements.txt
```

- 依赖仅包含 `httpx`、`pydantic`、`playwright`、`patchright`，无 Web 框架或前端依赖。
- 浏览器兜底路径**优先复用本机已安装的 Chrome 或 Edge**，通常无需额外下载 Chromium。
- 默认数据目录为 `~/.boss-job-radar-skill`（可通过 `--data-dir` 或 `BOSS_SKILL_DATA_DIR` 覆盖），浏览器临时目录自动落在 `<data_dir>/.tmp`，可规避 Windows 系统 Temp 目录权限限制。
- 若用户只想先体验完整链路或无登录态，可直接运行离线演示模式：
  ```bash
  python scripts/boss_radar.py collect --demo --format markdown
  ```

### 2. 登录态检查与手动登录

在执行实时采集前，先检查本地登录态是否有效：

```bash
python scripts/boss_radar.py check-session
```

退出码含义：
- `0`：登录态有效（复用缓存 `.session.json` 或已自动刷新），可直接进入步骤 3 采集。
- `1`：登录态过期或未登录，**必须引导用户在本机手动执行扫码登录**：
  ```bash
  python scripts/boss_radar.py login
  ```
  窗口打开后请用户使用手机 BOSS 直聘 App 扫码或手机号登录，登录成功后脚本会自动校验接口并写入 `.session.json`。
- `2`：网络异常或使用 `--no-refresh` 时跳过刷新，可稍后重试或去掉 `--no-refresh` 再检查。

> [!CAUTION]
> **严禁尝试绕过登录墙、滑块验证码或任何反爬安全验证。** 遇到安全验证或登录提示时，一律暂停并通知用户自行在可见浏览器窗口中完成操作，或等待冷却结束。

### 3. 执行岗位采集与多格式输出

登录态就绪后，按用户指定的城市、关键词与条数上限执行采集：

```bash
python scripts/boss_radar.py collect --city 全国 --keyword "AI 应用" --limit 30 --format markdown
```

常用操作：
- **自定义城市或区县**：内置全国 + 121 座主要城市（共 122 个标准编码）；若用户输入未内置的区县/小城，脚本会自动回退全国编码并将地名拼入关键词联合检索。可用 `python scripts/boss_radar.py cities --query 杭州` 查询内置编码。
- **查询本地历史库与二次筛选**：
  ```bash
  python scripts/boss_radar.py list --only-new --min-salary 20 --skill Python --sort salary_desc --format markdown
  ```
- **导出为 CSV / JSON 文件**：
  ```bash
  python scripts/boss_radar.py export --format csv --output jobs.csv --only-new
  ```

### 4. 结构化中文表格输出规范

向用户汇报采集结果时，应保留或整理为包含以下 7 列的结构化中文 Markdown 表格，并在顶部简述检索条件、总条数、今日新增数与更新数：

| 新增标记 | 岗位名称 | 公司与区域 | 薪资（12 薪标准 / 原始） | 经验 / 学历 | HR 活跃度 / 首次发现 | 核心技能 |
| --- | --- | --- | --- | --- | --- | --- |
| 🆕 今日新增 | [岗位名称](https://www.zhipin.com/job_detail/example.html) | 示例公司（上海·浦东新区） | 35.0-56.2K/月（原 28-45K·15薪） | 3-5年 / 本科 | 刚刚活跃 / 2026-12-11 09:00 | Python / Agent / RAG |

说明：
- **新增标记**：基于 SQLite 历史去重结果，当日首次发现标为 `🆕 今日新增`，历史已存在岗位标为 `历史`。
- **岗位名称**：必须保留 BOSS 直达详情链接（无详情链接时自动回退对应城市与岗位的搜索链接）。
- **薪资**：所有月薪/多薪/年薪/日薪统一折算为 12 薪口径的 `K/月`，同时保留原始薪资便于核对。

### 5. 配置每日定时岗位监控

可将本 Skill 配合定时自动化工具实现每日早报推送：

- **Orca 自动化（Automation）**：创建每日定时任务（例如工作日 09:00），提示词指定调用 `boss-job-radar` Skill 执行 `collect --city <目标城市> --keyword "<关键词>" --limit 30 --format markdown`，并筛选 `🆕 今日新增` 岗位汇总汇报；若 `check-session` 返回 `1`，则提醒用户重新执行 `login`。
- **系统定时任务（cron / Windows 任务计划程序）**：
  - Linux / macOS `crontab` 示例（每日 09:00 采集并导出 Markdown）：
    ```cron
    0 9 * * 1-5 python3 /path/to/scripts/boss_radar.py collect --city 上海 --keyword "AI 应用" --limit 30 --format markdown --output ~/boss-daily.md
    ```
  - Windows 任务计划程序：将程序设为 `python.exe`，参数设为 `C:\path\to\scripts\boss_radar.py collect --city 上海 --keyword "AI 应用" --format markdown --output %USERPROFILE%\boss-daily.md`。

---

## 环境变量说明

| 变量名 | 默认值 | 说明 |
| --- | --- | --- |
| `BOSS_SKILL_DATA_DIR` | `~/.boss-job-radar-skill` | SQLite 数据库、浏览器 profile、会话缓存与 `.tmp` 存储目录 |
| `BOSS_SOURCE` | `auto` | 采集路径：`auto`（接口优先、失败回退浏览器）、`api`（仅接口）、`browser`（仅浏览器） |
| `BOSS_DIRECT` | `true` | 浏览器模式是否默认直连并禁用系统代理（未配置 `BOSS_PROXY` 时生效） |
| `BOSS_PROXY` | 空 | 可选自定义代理（如 `http://user:pass@host:port`），支持 `{session}` 占位符配合 `BOSS_PROXY_SESSION` |
| `BOSS_SESSION_TTL` | `900` | `.session.json` 会话缓存有效期（秒），有效期内纯接口复用 |
| `BOSS_COOLDOWN_SECONDS` | `1800` | 命中安全验证后的风控冷却时长（秒） |
| `BOSS_HEADLESS` | `false` | 浏览器兜底路径是否无头运行（建议保持 `false` 以便人工处理验证） |
| `BOSS_LOGIN_WAIT` | `300` | `login` 子命令等待扫码登录的最长秒数 |
| `OPENAI_API_KEY` | 空 | 可选 OpenAI 兼容 API Key；留空则自动使用零成本规则引擎提炼技能与摘要 |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | 可选 OpenAI 兼容接口地址 |
| `OPENAI_MODEL` | `gpt-4o-mini` | 可选清洗模型名称 |

---

## 合规与使用边界

1. 仅用于个人求职信息整理与岗位趋势研究，请控制合理采集频率，严禁高并发抓取或商业转售。
2. 遵循平台认证机制：登录与安全验证必须由用户本人手动完成，禁止以任何技术手段绕过验证码或反爬挑战。
3. 请妥善保管本地 `<data_dir>` 中的 `.session.json` 与 `browser_profile/`，切勿将其提交到任何公开代码仓库。
