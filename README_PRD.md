# BOSS 直聘岗位雷达 Agent Skill（`boss-job-radar-skill`）产品需求文档（PRD）

| 文档属性 | 说明 |
| --- | --- |
| **产品名称** | BOSS 直聘岗位雷达 Agent Skill（`boss-job-radar-skill`） |
| **产品定位** | 面向多平台 AI Coding Agent 的轻量、自包含岗位采集、12 薪标准化与增量监控 Skill |
| **在线交互展示页** | [https://zyh1901519038-ops.github.io/boss-job-radar-skill/](https://zyh1901519038-ops.github.io/boss-job-radar-skill/) |
| **源码仓库** | [https://github.com/zyh1901519038-ops/boss-job-radar-skill](https://github.com/zyh1901519038-ops/boss-job-radar-skill) |
| **同源全栈看板** | [boss-job-radar](https://github.com/zyh1901519038-ops/boss-job-radar)（在线 Demo：[boss-job-radar.onrender.com](https://boss-job-radar.onrender.com)） |
| **开源协议** | MIT License |

---

## 第一章：项目背景与定位

### 1.1 业务痛点

在求职季或长期关注细分岗位市场（例如 `全国 · AI 应用`）时，候选人与行业研究者普遍面临四类高频痛点：

1. **信息筛选低效**：每日需要手动打开网页重复切换城市与关键词，无法自动识别「今日首次出现的新岗位」与「反复刷出的历史旧岗位」。
2. **薪资口径不统一**：招聘列表同时混杂 `20-32K`（12 薪）、`28-45K·15薪`（多薪）、`42-60W/年`（年薪）、`300-400元/天`（日薪）以及面议，人工横向对比成本极高。
3. **重型工具部署门槛高**：传统爬虫或全栈看板往往需要配置数据库、后端服务、前端构建或常驻进程，不适合「随时在对话框里查一下」或「嵌入现有 Agent 工作流」的轻量需求。
4. **隐私与风控边界模糊**：部分工具试图以高并发或违规手段绕过验证，极易触发平台风控或造成本地登录态泄露。

### 1.2 为什么封装为独立、开放标准的 Agent Skill

随着 Orca、Claude Code、Codex、Antigravity 等 AI Coding Agent 普及，基于 `SKILL.md`（YAML frontmatter + 执行剧本）的开放 Skill 范式成为连接专业脚本与自然语言工作流的最佳载体：

- **零常驻服务、极简依赖**：仅依赖 `httpx`、`pydantic`、`playwright`、`patchright`，无需 FastAPI、uvicorn、APScheduler 或前端构建工具。
- **渐进式披露（Progressive Disclosure）**：平时仅向 Agent 暴露几十字的元数据触发条件，仅在命中求职/岗位监控意图时才按需加载完整剧本与 CLI 脚本，显著节省上下文窗口。
- **自然语言 + 定时自动化闭环**：既支持终端 CLI 一键执行，也支持在 Agent 中通过一句话触发「检查登录态 → 采集 → 12 薪折算 → 去重打标 → 输出表格/CSV」，并可无缝接入每日早报自动化。

### 1.3 与全栈 Web 看板 `boss-job-radar` 的互补定位

`boss-job-radar-skill` 与同源全栈项目 [boss-job-radar](https://github.com/zyh1901519038-ops/boss-job-radar) 共享核心采集与清洗工程沉淀，但在产品形态上形成清晰互补：

| 对比维度 | `boss-job-radar-skill`（本产品） | `boss-job-radar`（全栈 Web 看板） |
| --- | --- | --- |
| **产品形态** | 开放标准 Agent Skill + 单入口 CLI 脚本 | FastAPI + 前端可视化 Web 看板 + 内置调度器 |
| **部署复杂度** | 极低：`npx skills add` + `pip install` 即可使用 | 中等：需启动 Web 后端服务与静态页面 |
| **交互方式** | 自然语言对话（Orca / Claude Code / Codex / Antigravity）或 CLI | 浏览器图形化界面、筛选表单与图表 |
| **自动化方式** | 复用 Agent 平台自动化（如 Orca Automation）或系统 cron | 依赖内置 APScheduler 常驻进程 |
| **数据输出** | Markdown 7 列表格、JSON、CSV 直接回传对话或落盘 | 页面看板浏览 + 导出 |
| **核心适用人群** | 开发者、AI Agent 重度用户、追求轻量高效早报的求职者 | 偏好图形化操作界面、需要直观看板展示的用户 |

---

## 第二章：目标用户与核心使用场景

### 2.1 目标用户画像

- **技术岗与 AI 领域求职者**：希望每日自动追踪「全国 / 目标城市」的新增高薪岗位，按统一 12 薪口径筛选核心匹配职位。
- **AI Coding Agent 重度用户**：日常在 Orca、Claude Code、Codex、Antigravity 中工作，希望用自然语言直接调用外部数据能力并沉淀结构化表格。
- **招聘与市场研究分析人员**：需要低频、合规地采样特定城市与方向的技能词分布、薪资区间与活跃度。

### 2.2 3 步零门槛上手路径

1. **安装 Skill 与轻量依赖**：执行 `npx skills add zyh1901519038-ops/boss-job-radar-skill` 并安装 `requirements.txt`。
2. **零配置离线验通或建链登录**：
   - 先运行 `collect --demo --format markdown`，无需外网与登录即可 3 秒验证完整采集、12 薪折算、SQLite 去重与渲染链路；
   - 进入实时采集前，执行 `check-session` 检查会话，未登录时通过 `login` 唤起本机 Chrome/Edge 手动扫码登录。
3. **实时检索与持续监控**：按需执行 `collect` / `list` / `export`，或在 Agent 中配置每日定时早报。

### 2.3 核心使用场景

| 场景分类 | 典型用户诉求 | 系统响应行为 |
| --- | --- | --- |
| **场景 A：CLI 即时采集** | 终端快速拉取 `全国 · AI 应用` 前 30 条岗位并输出 Markdown 表格 | 优先复用 `.session.json` 直连接口，1.6s 左右完成拉取、清洗、入库并渲染 7 列 Markdown 表格 |
| **场景 B：多 Agent 自然语言调用** | 在 Orca / Claude Code / Codex / Antigravity 中提问「查一下上海最新的 AI 应用岗位并标出今日新增」 | Agent 读取 `SKILL.md` 剧本，先调 `check-session`，有效则调 `collect`，按规范返回表格与汇总 |
| **场景 C：本地历史库二次筛选** | 从历史累积的 SQLite 库中筛选「仅今日新增 + 标准月薪 >= 20K + 含 Python/RAG」并导出 CSV | 调用 `list` 或 `export` 子命令离线执行，毫秒级返回结果，零网络请求 |
| **场景 D：每日定时自动化推送** | 工作日 09:00 自动拉取增量岗位并推送早报；若会话过期则主动提醒扫码 | 通过 Orca Automation 或系统 `cron`/任务计划程序定时触发；`check-session` 返回退出码 `1` 时仅提醒人工 `login`，绝不强刷 |

---

## 第三章：功能需求与 CLI 契约

### 3.1 统一入口与路径自举

所有功能收敛在单一入口脚本 `skills/boss-job-radar/scripts/boss_radar.py`，内置 `sys.path` 自举逻辑与 UTF-8 stdio 重配置，**无需设置 `PYTHONPATH`**，在 Windows、macOS、Linux 下均可直接运行。

数据目录解析优先级：`--data-dir` > 环境变量 `BOSS_SKILL_DATA_DIR` > 默认 `~/.boss-job-radar-skill`（内含 `jobs.db`、`.session.json`、`browser_profile/`、`.tmp/`）。

### 3.2 核心子命令契约

| 子命令 | 核心职责 | 关键参数 | 默认值与约束 |
| --- | --- | --- | --- |
| `collect` | 执行岗位采集、薪资标准化、清洗、SQLite 去重入库与格式化输出 | `--city`、`--keyword`、`--limit`、`--format`、`--demo`、`--output`、`--data-dir` | `--city 全国`、`--keyword "AI 应用"`、`--limit 30`（范围 `1-100`）、`--format markdown`（可选 `json` / `csv`） |
| `login` | 唤起本机持久化 Chrome/Edge 窗口，引导用户手动扫码登录并校验写入 `.session.json` | `--wait`、`--data-dir` | `--wait 300`（最长等待秒数，支持环境变量 `BOSS_LOGIN_WAIT`） |
| `check-session` | 探测当前登录态是否可用，支持仅检查磁盘缓存或自动刷新 | `--no-refresh`、`--format`、`--data-dir` | `--format text`（可选 `json`），输出 `checked_at` / `ok` / `stage` / `code` / `message` |
| `list` | 离线查询并筛选本地 SQLite 历史岗位库 | `--city`、`--keyword`、`--only-new`、`--min-salary`、`--max-salary`、`--skill`、`--sort`、`--limit`、`--format`、`--data-dir` | `--sort newest`（可选 `salary_desc` / `salary_asc`）、`--format markdown`（可选 `json` / `csv`） |
| `cities` | 查询内置全国 122 城（全国 + 121 座主要城市）BOSS 标准编码 | `--query`、`--format` | `--format table`（可选 `json`），支持按城市名或编码子串过滤 |

> 补充说明：CLI 另提供 `export` 便捷子命令（与 `list` 共用全部筛选参数，默认 `--format csv --output -`），方便脚本流水线直接导出文件。

### 3.3 输出格式契约

1. **Markdown（默认）**：顶部输出检索条件与本轮统计摘要（获取条数 / 新增条数 / 更新条数），主体为 7 列标准表格：
   - `新增标记`（`🆕 今日新增` 或 `历史`）
   - `岗位名称`（保留 BOSS 直达详情链接；无详情链接时自动回退对应城市与岗位的搜索页链接，并转义管道符 `|`）
   - `公司与区域`（如 `星云智算科技（上海·浦东新区·张江）`）
   - `薪资（12 薪标准 / 原始）`（如 `35.0-56.2K/月（原 28-45K·15薪）`）
   - `经验 / 学历`
   - `HR 活跃度 / 首次发现`
   - `核心技能`（` / ` 分隔的 3 项核心技能）
2. **JSON**：顶层包含 `total`、`items`（完整 `JobRecord` 字段列表）及可选 `meta`（检索条件、采集模式、新增/更新计数、数据目录）。
3. **CSV**：UTF-8 编码，19 列完整字段（`今日新增`、`岗位名称`、`公司`、`城市`、`区域`、`原始薪资`、`标准月薪下限(K)`、`标准月薪上限(K)`、`薪资说明`、`经验`、`学历`、`公司规模`、`HR活跃度`、`核心技能`、`摘要`、`清洗模式`、`首次发现时间`、`最近更新`、`岗位链接`）。

### 3.4 退出码约定

| 退出码 | 适用命令 | 语义说明 | Agent 后续动作建议 |
| --- | --- | --- | --- |
| `0` | 全部子命令 | 执行成功；对于 `check-session` 表示登录态有效（`cached` 或 `refreshed`） | 继续执行 `collect` 或直接向用户汇报结果 |
| `1` | `collect` / `login` / `check-session` | 采集失败、触发安全验证等待超时、登录超时或会话已过期（`expired`） | 暂停自动化抓取，明确提醒用户手动执行 `login` 或稍后重试 |
| `2` | `check-session` / 参数解析 | `check-session --no-refresh` 无缓存跳过刷新（`skipped`），或 CLI 参数非法 | 去掉 `--no-refresh` 重新探测，或修正命令参数 |

### 3.5 离线 `--demo` 体验模式

- 内置 6 条完全脱敏的演示样本（默认覆盖 `全国 · AI 应用`，并支持根据 `--city` / `--keyword` 动态适配展示）。
- 6 条样本完整覆盖 **多薪（15 薪 / 14 薪）、年薪（W/年）、普通月薪、日薪（元/天）、薪资面议** 全部 5 类口径。
- 全链路复用真实 `cleaner`、`Storage`（SQLite 入库去重）与三格式渲染器，既是面试官与新用户的零门槛体验入口，也是 CI 离线端到端测试的核心基准。

### 3.6 环境变量配置矩阵

| 变量名 | 默认值 | 作用说明 |
| --- | --- | --- |
| `BOSS_SKILL_DATA_DIR` | `~/.boss-job-radar-skill` | SQLite、浏览器 profile、会话缓存与 `.tmp` 根目录 |
| `BOSS_SOURCE` | `auto` | 采集策略：`auto`（接口优先，失败回退浏览器）/ `api` / `browser` |
| `BOSS_DIRECT` | `true` | 浏览器模式默认直连，绕开本地共享代理出口（未配置 `BOSS_PROXY` 时生效） |
| `BOSS_PROXY` | 空 | 可选自定义代理（支持 `{session}` 占位符与 `BOSS_PROXY_SESSION` 联动） |
| `BOSS_SESSION_TTL` | `900` | `.session.json` 会话复用有效期（秒） |
| `BOSS_COOLDOWN_SECONDS` | `1800` | 触发安全验证后的风控冷却时长（秒） |
| `BOSS_HEADLESS` | `false` | 浏览器兜底路径是否无头运行（建议保持 `false` 便于人工处理验证） |
| `BOSS_LOGIN_WAIT` | `300` | `login` 子命令等待扫码登录的最长秒数 |
| `OPENAI_API_KEY` | 空 | 可选 OpenAI 兼容 API Key；留空自动降级零成本规则引擎 |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | 可选 OpenAI 兼容接口地址 |
| `OPENAI_MODEL` | `gpt-4o-mini` | 可选大模型清洗模型名称 |

---

## 第四章：架构设计与核心数据链路

### 4.1 目录与模块架构

```text
boss-job-radar-skill/
├── README.md                              # 项目总览与快速开始
├── README_PRD.md                          # 正式中文产品需求文档（本文档）
├── docs/
│   └── index.html                         # 单文件自包含企业级交互展示页（GitHub Pages）
├── skills/boss-job-radar/
│   ├── SKILL.md                           # Agent Skill 渐进式披露规范（YAML frontmatter + 剧本）
│   └── scripts/
│       ├── boss_radar.py                  # 统一 CLI 入口与 Markdown/JSON/CSV 渲染器
│       ├── boss_api.py                    # 搜索接口直连、.session.json 缓存、登录引导与探活
│       ├── collector.py                   # 双通道调度、浏览器兜底采集、PUA 薪资解码与 --demo 样本
│       ├── stealth.py                     # 本机 Chrome/Edge 启动、风控冷却与 .tmp 目录隔离
│       ├── cleaner.py                     # 12 薪标准化折算、规则引擎清洗与可选 LLM 增强
│       ├── storage.py                     # SQLite 持久化、job_key 去重与今日新增打标
│       └── city_codes.py                  # 全国 122 城真实编码与自定义区县回退联合检索
└── tests/
    └── test_skill.py                      # 全离线单元测试与文档资产合规校验
```

### 4.2 核心数据链路图

```mermaid
flowchart LR
    U["用户自然语言 / CLI 命令"] --> SK["SKILL.md 渐进式披露"]
    SK --> CLI["boss_radar.py 统一入口"]
    CLI --> CHK{"check-session 探活"}
    CHK -- "退出码 1（过期）" --> MAN["提示用户执行 login 手动扫码"]
    CHK -- "退出码 0（有效）" --> COL["collector.py 双通道采集"]
    CLI -- "--demo 离线模式" --> DEMO["内置 6 条脱敏样本"]

    subgraph COLLECT["双通道采集层"]
        COL --> API["通道一：httpx 接口直连<br/>复用 .session.json（15min TTL）"]
        API -- "成功（~1.6s）" --> RAW["RawJob 标准化原始结构"]
        API -- "失败回退（auto）" --> BRW["通道二：持久化 Chrome/Edge<br/>卡片优先判定 + 温和滚动 + PUA 解码"]
        BRW --> RAW
    end

    DEMO --> RAW
    RAW --> CLN["cleaner.py 清洗层<br/>12 薪折算 + 规则/LLM 降级"]
    CLN --> DB[("storage.py SQLite<br/>job_key 去重 + 今日新增打标")]
    DB --> OUT["渲染输出<br/>Markdown / JSON / CSV"]
```

### 4.3 关键子系统设计

1. **`SKILL.md` 渐进式披露**：
   - YAML frontmatter 声明唯一 `name: boss-job-radar` 与中英双语触发描述，确保各 Agent 平台在用户提及 BOSS 招聘、岗位监控、12 薪对比、定时推送时高准确率激活。
   - 正文严格按「环境准备 → `check-session` / `login` → `collect` / `list` / `export` → 7 列输出规范 → 定时自动化 → 合规边界」分层编写，避免 Agent 跳过会话检查或擅自尝试绕过验证。
2. **双通道采集引擎（接口直连优先 + 浏览器兜底）**：
   - **优先路径**：`boss_api.py` 读取 `<data_dir>/.session.json` 中的 `User-Agent` 与 `cookies`，在 `BOSS_SESSION_TTL`（默认 900s）内通过 `httpx` 直连 `/wapi/zpgeek/search/joblist.json`，单轮 30 条岗位平均耗时约 `1.6s`，无浏览器窗口闪烁。
   - **兜底路径**：当 `BOSS_SOURCE=auto` 且接口异常时，自动降级为 `patchright`（或 `playwright`）加载持久化 `browser_profile` 并优先复用本机 Chrome/Edge；采用「卡片优先判定（`cards_ready`）」避免误判非阻塞浮层，辅以温和滚动分页与拟人驻留间隔。
3. **12 薪标准化与规则/LLM 清洗降级**：
   - 统一公式：
     - 普通月薪 `20-32K` → `20.0 - 32.0K/月`
     - 多薪 `28-45K·15薪` → `min * 15 / 12` ~ `max * 15 / 12`（`35.0 - 56.2K/月`，标注 `含15薪折算`）
     - 年薪 `42-60W/年` → `min * 10 / 12` ~ `max * 10 / 12`（`35.0 - 50.0K/月`，标注 `年薪折算月薪`）
     - 日薪 `300-400元/天` → `min * 22 / 1000` ~ `max * 22 / 1000`（`6.6 - 8.8K/月`，标注 `按22天日薪折算`）
     - 面议或异常文本 → 置空数值并附清晰说明，绝不污染排序。
   - 清洗策略：默认启用零 API Key 规则引擎提取 3 项核心技能与 25 字中文摘要；当用户配置 `OPENAI_API_KEY` 时平滑升级至 OpenAI 兼容大模型，若接口超时或报错自动回退规则引擎，保障流水线永不中断。
4. **SQLite 去重与今日新增打标**：
   - 基于标准化后的职位唯一键（`job_key`）执行 `UPSERT`：首次入库记录 `first_seen_at` 与 `last_seen_at`；后续批次命中相同岗位时保留 `first_seen_at` 仅刷新 `last_seen_at` 与最新活跃度/薪资。
   - 查询时将 `first_seen_at` 日期前缀与当日比对，精准产出 `is_new_today`（`🆕 今日新增` vs `历史`）。
5. **全国 122 城编码与区县自动回退**：
   - 内置「全国（`100010000`）」及 121 座主要城市编码，自动清洗「市」后缀（如 `北京市` → `北京`）。
   - 当用户输入未内置的区县或县级市（如 `昆山`、`宜宾` 等自定义地名）时，自动回退全国编码 `100010000` 并将地名拼入检索词联合查询（若关键词已含该地名则自动去重）。

---

## 第五章：工程难题、合规边界与技术复盘

### 5.1 难题一：BOSS 网页端门槛与接口分层

- **现象**：已登录但未在网页端完善简历的账号，直接访问 `/web/geek/jobs` 时经常被重定向至 `/web/geek/guide` 引导页，导致传统纯 DOM 抓取方案大面积失效。
- **方案**：通过分层探测发现，数据接口 `/wapi/zpgeek/search/joblist.json` 在登录态有效时可直接返回结构化 `zpData.jobList`。因此将架构升级为「首页提取会话缓存 `.session.json` + 15 分钟 TTL 内纯 `httpx` 直连接口」作为主路径，仅在接口受限时降级浏览器兜底，同时显著提升速度并降低页面交互频率。

### 5.2 难题二：私有区图标字体薪资解码与正则防脏校验

- **现象**：BOSS 网页端为防止简单文本抓取，将薪资数字渲染为 Unicode 私有区（PUA）自定义图标字体（常见自 `U+E031` 起连续 10 个码位映射 `0-9`），直接读取 DOM 文本会得到乱码字符。
- **方案**：在 `collector.py` 的 `decode_salary` 中实现可配置基址（`BOSS_SALARY_DIGIT_BASE`，默认 `0xE031`）的码位映射，同时过滤无关私有区噪声字符（`0xE000-0xF8FF`）；解码后再通过严格薪资正则 `_VALID_SALARY_RE` 与上下限防倒挂校验（如拦截 `50-20K`、`???乱码`），不合法文本一律置空而非脏写入库。

### 5.3 难题三：Windows Temp 目录权限隔离与跨平台兼容

- **现象**：在 Windows 多用户或受限终端环境下，Playwright/Patchright 启动本机 Chrome/Edge 时经常因系统全局 `TEMP` 目录权限冲突或残留锁文件导致启动失败；同时 Windows 控制台默认 GBK 编码易在输出中文与 Emoji（`🆕`）时触发 `UnicodeEncodeError`。
- **方案**：
  - `stealth.ensure_temp_dir` 将浏览器临时目录强制隔离至 `<data_dir>/.tmp`；
  - `boss_radar._configure_stdio` 启动即对 `stdout`/`stderr` 重配置 UTF-8 编码与安全容错；
  - 脚本顶部通过 `SCRIPTS_DIR` 自举插入 `sys.path`，消除不同 Agent 宿主工作目录差异。

### 5.4 难题四：严格合规与人机协同边界

本项目在设计之初即确立不可逾越的合规红线：

1. **绝不绕过任何安全验证**：不集成任何打码平台、滑块破解、验证码自动识别或风控对抗脚本。
2. **明确的人机协同机制**：`detect_verification` 精准区分登录墙与安全验证路径/控件；一旦命中，立即暂停自动化并在可见浏览器窗口中提示用户手动完成，或写入 `.risk-cooldown.json` 进入 1800 秒冷却期，避免重复请求触发账号风险。
3. **凭据本地最小化隔离**：`.session.json` 与 `browser_profile/` 均保存在用户本地 `<data_dir>`，并已纳入 `.gitignore`，严禁提交至代码仓库或明文外传。

---

## 第六章：质量保障、验收指标与演进路线

### 6.1 离线单元测试与双平台 CI

- **全离线单测体系（`tests/test_skill.py`）**：不依赖外网、不依赖真实登录态与外部浏览器，稳定覆盖：
  1. 122 城编码目录、自定义区县回退与详情/搜索链接构造；
  2. 5 类薪资 12 薪标准化折算与 PUA 图标字体解码/防脏拦截；
  3. SQLite 跨日去重、`first_seen_at` 保留、`🆕 今日新增` 精准打标与多维筛选；
  4. Markdown（含管道符转义）、JSON、CSV 三格式渲染契约；
  5. 无 `PYTHONPATH` 独立子进程端到端 CLI 运行（`collect --demo` / `export` / `check-session` / `cities`）；
  6. 会话缓存 TTL、风控冷却状态机与 `.tmp` 目录重定向；
  7. `SKILL.md` YAML frontmatter 合法性，以及 `README_PRD.md`、`docs/index.html` 关键资产与零隐私残留校验。
- **双平台持续集成（`.github/workflows/ci.yml`）**：在 `ubuntu-latest` 与 `windows-latest`（Python 3.11）双矩阵自动执行 `ruff check skills tests`（0 报错）与 `pytest -v`（100% 通过）。

### 6.2 核心验收指标

| 指标维度 | 目标验收标准 | 当前状态 |
| --- | --- | --- |
| **代码规范** | `ruff check skills tests` 0 警告、0 报错 | 已达成 |
| **自动化测试** | `pytest -v` 双平台（Linux + Windows）100% 通过 | 已达成 |
| **零门槛体验** | `collect --demo` 无需登录与外网 < 1s 完成全链路输出 | 已达成 |
| **接口采集耗时** | 有效 `.session.json` 复用下，单轮 30 条岗位 ~1.6s 返回 | 已达成 |
| **城市覆盖能力** | 内置全国 + 121 城精确编码，自定义区县 100% 自动回退联合检索 | 已达成 |
| **合规与隐私安全** | 零个人隐私硬编码残留、零验证码绕过逻辑、会话文件全量 `.gitignore` | 已达成 |

### 6.3 后续演进路线

- **v1.1 筛选与推送增强**：支持按经验/学历/融资阶段/公司规模组合过滤，新增飞书/企微/钉钉 Webhook 每日新增摘要卡片推送模板。
- **v1.2 多工具生态互通**：提供轻量 MCP（Model Context Protocol）Server 包装层，与现有 `SKILL.md` 共享同一套 `scripts/` 核心模块。
- **v1.3 轻量趋势洞察**：基于本地 SQLite 历史快照，提供 CLI 维度的「关键词薪资分位数（P25/P50/P75）」与「Top 10 高频技能词周环比变化」统计报告。
