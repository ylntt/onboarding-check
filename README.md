# Git 仓库接入体检

> 粘贴一个公开 Git 仓库地址，30 秒内得到一份**可执行的接入体检报告**：
> 接入就绪度评分、按严重度排序的风险清单、以及「先改哪个」的修复顺序。

题目要求的六件事它都做：README / 依赖清单 / 启动脚本完整度、Windows 专用脚本、硬编码路径、
密钥与敏感信息风险、可视化 + 评分 + 风险清单，外加 AI 接入建议。
设计取舍与规则表见 [DESIGN.md](DESIGN.md)。

---

## 1. 快速开始

### Docker（推荐）

```bash
git clone <this-repo> && cd git-onboarding-check
cp .env.example .env          # 填 LLM_API_KEY 可获得 AI 建议；不填也能正常用
docker compose up --build
# 打开 http://127.0.0.1:8000
```

### 本地

```bash
python -m venv .venv && .venv/Scripts/activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python app.py
# 打开 http://127.0.0.1:8000
```

> **为什么提交了 `frontend/dist`**：这样评审只要 `pip install` 就能看到完整界面，不必装 Node。
> 改了前端代码后重新构建：`cd frontend && npm install && npm run build`。

### 不起 Web 也能用（命令行）

```bash
python -m backend.cli https://github.com/psf/requests        # 直接输出 Markdown 报告
python -m backend.cli https://github.com/psf/requests --json # 机器可读
python -m backend.cli --local fixtures/trap-repo             # 分析本地目录（回归测试用）
```

### 一键看「最差情况」

首页示例里有一个虚线按钮 **陷阱仓（全问题样本）**，点它直接分析仓库内的 `fixtures/trap-repo`：
那个仓库故意集齐了唯一 Windows 入口、`.env` 入库、硬编码盘符路径、未声明依赖、脚本断链、
README 命令失效等问题，能一次看到 `BLOCKED` 结论、3 条阻塞项和完整的风险清单。
不需要网络、不消耗 GitHub 配额，适合录屏与评审。
（公网部署请设 `ALLOW_LOCAL_DEMO=0` 关闭该入口。）

### 测试

```bash
pip install -r requirements-dev.txt
python -m pytest tests -q
```

49 个用例，核心是 `fixtures/trap-repo/` 这个**故意集齐所有问题**的陷阱仓：
既断言"该报的必须报"，也断言"不该报的绝不能报"（占位符、文档示例路径、测试夹具里的假 key）。

---

## 2. 它到底检查什么

六个维度，每个维度由若干子检查项组成（完整权重表见 [DESIGN.md](DESIGN.md#5-六个检测器-checkers)）。

| 维度 | 关键检查 | 说明 |
| --- | --- | --- |
| 文档完整度 | README 存在与内容量、安装/运行/配置/环境要求章节、LICENSE、相对链接有效性 | 章节判定只认"标题"或"标签行"，避免一句话带过就算有 |
| 依赖清单 | 清单与 lockfile、**import ↔ 声明比对**、运行时版本约束、版本固定、内网源 | 可选依赖（写进 `try/except ImportError`）按 P2 报，不误伤 |
| 启动脚本 | 启动入口、**脚本断链**、入口文件存在性、构建/测试命令、外部服务编排 | 断链 = 脚本引用的文件不存在，接入时必然踩 |
| 跨平台性 | Windows 脚本是否唯一入口、有无跨平台等价物、包脚本内联 Windows 命令、MSVC 独占 | 按"语义"分级，不按文件数量 |
| 硬编码路径 | 盘符路径、`/Users/`、`/home/`、UNC、WSL 挂载、`%USERPROFILE%` | 三层降噪：路径语义 / 注释与文档 / 目录权重 |
| 密钥与敏感信息 | 私钥、云 AK、LLM Key、平台令牌、带密码连接串、`.env` 入库、`.gitignore` 覆盖、高熵弱信号 | 命中的值一律脱敏后才回传 |

### 差异化：交叉校验（把"规则命中"变成"逻辑矛盾"）

| 校验 | 能抓到的真实痛点 |
| --- | --- |
| README 里的命令 ↔ manifest / Makefile | 文档写 `npm run dev`，但根本没有这个脚本（DOC-007） |
| 脚本 ↔ 文件系统 | `"dev": "sh scripts/dev.sh"` 而文件不存在（RUN-002） |
| import ↔ 声明依赖 | 用了 `axios` 却没写进 `package.json`（DEP-003） |
| 代码读的 env ↔ `.env.example` | 少配一个变量就起不来（DOC-008） |
| Windows 入口 ↔ 跨平台入口 | 只有 `setup.bat`，没有 `.sh` / Makefile（WIN-001/002） |

接入者踩坑最多的从来不是"没有文档"，而是"文档写的命令跑不起来"。

---

## 3. 评分怎么算

```
维度分 = 通过子项权重之和 / 适用子项权重之和      # na 不进分母
总分   = Σ(维度权重 × 维度分)，权重合计 100
```

- **Gate 一票否决**：检出私钥 / 云 AK / LLM Key / 平台令牌 / 带密码连接串 / `.env` 入库 / 凭据文件
  任一条 → 结论直接锁 `BLOCKED`（分数照算，但结论以阻塞为准）。
  理由：真实凭据泄露不是"扣 15 分"的事，混进加权里会被其他优点抵消。
- **四档结论**：≥85 可直接接入 / 70–84 轻微修补 / 50–69 需要改造 / <50 不建议直接接入。
- **防虚高**：文件数 < 5 时标"样本不足"且不允许给"可直接接入"；维度显示"通过/适用"与置信度。

**AI 不参与打分**。模型只做"第二意见 + 修复排期"，UI 上并排展示，出现分歧时以规则为准并把分歧标出来。

---

## 4. AI 怎么用（加分项）

1. **只送结构化画像，不送源码**：语言分布、manifest 摘要、脚本清单、规则命中摘要、README 前 2000 字。
   单次输入约 2.7k tokens，成本可控且不会因仓库过大而失效。
2. **输出强约束**：固定 JSON schema（`executive_summary` / `onboarding_estimate` / `top_risks_ranked` /
   `fix_plan` / `confidence` / `caveats`），`response_format=json_object`，温度 0.2。
3. **三道防幻觉**：
   - 封闭证据集：风险条目只能引用 `evidence_index` 里存在的 `evidence_id`；
   - **生成后回溯校验**：引用了不存在的证据 → 该条丢弃并在 UI 显示「已拦截 N 条无据引申」；
   - 一致性检查：规则判 BLOCKED 而 AI 给 high 置信度、或 P0 尚存却估计不足半天 → 标为分歧。
4. **失败必降级**：无 key / 超时 / 限流 / JSON 非法（会自动重试一次）→ 走规则模板生成摘要与排期，
   UI 标 `AI 降级（规则模板）`，报告主体完全不受影响。
5. **缓存**：`sha256(画像 + prompt 版本 + 模型)` 命中即秒回，同一 commit 二次打开零成本。

AI 答错的真实案例（编造证据位置、输出被截断）记录在 [AI_USAGE.md](AI_USAGE.md)。

---

## 5. 更新跟踪设计（题面第 5 条）

> 说明：按题目要求这一节只做**设计**，代码里未实现；实现所需的接入点都已在现有结构中留好
> （报告是 append-only 的、报告头带 `base_commit`、文件级结果可以按内容哈希缓存）。

### 5.1 怎么发现仓库更新

| 通道 | 做法 | 适用 |
| --- | --- | --- |
| **主动（主）** | GitHub push webhook → `POST /api/webhook/github`，校验 `X-Hub-Signature-256`，比对 payload 的 `after` 与报告的 `base_commit` | 长期跟踪 |
| **轮询（备）** | `GET /repos/{o}/{r}/commits?per_page=1` 带 `If-None-Match: <etag>`，304 响应**不消耗配额**；或用 `HEAD` 请求 codeload 只看 `Last-Modified` | 没有 webhook 权限时 |
| **手动** | 报告页「重新体检（生成新版本）」按钮，走同一条增量链路 | 演示与临时核查 |

判定条件只有一条：`head_sha != report.base_commit`。探测只需 1 次请求，不下载 tar。

### 5.2 怎么避免全量重算

三级缓存，逐级命中即短路：

| 级别 | Key | 效果 |
| --- | --- | --- |
| L1 tar 包 | `{owner}__{repo}__{sha}.tar.gz` | 同一 commit 再分析 < 1s（**已实现**，见 `acquire._download_tarball`） |
| L2 文件级结果 | `(文件内容 sha256, ruleset_version)` | 只对 diff 中的新增/修改文件重跑检测器；未变文件直接复用；删除文件从索引摘掉 |
| L3 维度聚合 | 每次 O(文件数) 线性重算 | 毫秒级，不值得做增量（增量状态腐化比省下的时间贵得多） |

规则改版时把 `ruleset_version` 自增，L2 整体失效重建——**用版本号换正确性，不做局部失效推断**。
现有代码里 `RULESET_VERSION` 已随报告一起落库，实现时把它拼进缓存 key 即可。

### 5.3 报告怎么标注所基于的 commit

每份报告头部固定渲染一条溯源带（已实现）：

```
基于 main@3c7baaa · 提交于 2026-10-26 · 分析于 2026-11-26 · 规则集 v1.0.0 · 工具 v1.0.0
```

数据落在报告 JSON 的 `repo.base_commit` / `repo.commit_date` / `created_at` / `tool.ruleset_version`。
更新跟踪落地后追加两个字段：`diff_from`（上一般报告 id）与 `change_summary`（分数变化 + 新增/已修复项），
并用 `GET /api/reports?repo=owner/name` 拿到版本序列做对比视图。

### 5.4 失败与限流怎么兜底

| 场景 | 处理 |
| --- | --- |
| 并发重复请求 | 单飞锁（`pipeline._lock_for`，按 repo key）——已实现 |
| API 限流 | 读 `X-RateLimit-Remaining` / `Retry-After` / `X-RateLimit-Reset`，指数退避（1→2→4s，上限 3 次）；支持 `GITHUB_TOKEN` 提升到 5000 次/小时——已实现 |
| 仓库不存在 / 转私有 / 被删 | 返回 `not_found` 可读提示，保留历史报告不删数据 |
| 下载或解压失败 | 校验 tar 可解压且文件数 > 0；失败则回退展示最近一份可用报告并标注 stale |
| 体积超限 | 超过 120MB 或解压超 400MB 直接拒绝，提示改用 `/tree/{branch}/{subdir}` 缩小范围——已实现 |
| LLM 失败 | 见第 4 节，只影响 AI 区块 |
| **报告 append-only** | 每次分析写新行，失败绝不覆盖历史；`latest` 由 `created_at` 决定——已实现 |

---

## 6. 架构

```
React + Vite ──HTTP──> FastAPI ──> pipeline
                                    ├─ acquire    URL 解析 / GitHub API / codeload tar / 安全解压
                                    ├─ inventory  文件清点、语言与类别、二进制嗅探、权重
                                    ├─ checkers   docs / deps / run / windows / paths / secrets
                                    │             + crosscheck（交叉校验）
                                    ├─ score      Gate + 子项通过率 + 四档结论
                                    ├─ ai         画像 → LLM → 校验 → 降级
                                    └─ store      SQLite（reports / ai_cache）+ tar 与解压目录缓存
```

**只发 3 个网络请求**：元信息、分支最新 commit、codeload tar 包。tarball **不计 API 配额**，
这是本工具不被 60 次/小时 卡死的关键（不用 `git clone`，也不逐文件取 raw）。

**只做静态分析，绝不执行被检仓库的代码**——不 `npm install`、不跑脚本、不构建。
所以"启动脚本完整度"评的是静态可验证度，不是"我替你跑通了"。

```
backend/app/
  config.py     预算/权重/阈值/凭据读取
  rules.py      规则集（正则、关键词、权重表）——规则即数据
  acquire.py    URL 解析（SSRF 白名单）、GitHub API、tar 下载与安全解压
  inventory.py  文件清点：语言、类别、权重、二进制嗅探
  parsers.py    package.json / requirements / pyproject / go.mod / Makefile 解析、import 抽取、熵
  context.py    扫描上下文：把所有"整理过的仓库事实"暴露给检测器
  checkers/     docs deps run windows paths secrets crosscheck
  score.py      Gate + 维度加权 + 防虚高
  ai.py         画像 / 调用 / Schema 校验 / 证据回溯 / 降级 / 缓存
  export_md.py  Markdown 报告导出
  pipeline.py   编排 + 进度 + 单飞锁
  store.py      SQLite（WAL）
  api.py        REST + 静态托管
```

---

## 7. 局限与已知问题

1. **不执行代码**：启动脚本只做静态一致性校验，不保证真的能跑起来。
2. **不查 git 历史**：只检测当前 HEAD。已删除但仍留在历史里的密钥不会被发现
   （设计上用 `git clone --filter=blob:none` + `git log -S` 实现，属延伸项）。
3. **仅 GitHub 公开仓库**：私有仓库需要 OAuth，48 小时内不划算；域名白名单写死在 `config.ALLOWED_HOSTS`。
4. **只对 Python 用 AST**：其他语言用正则 + 上下文降噪，复杂动态导入（`importlib`、`__import__`）会漏。
5. **密钥检测是启发式**：有误报也可能漏报；检出即按"疑似已泄露"处理，不代表确认泄露。
6. **依赖漏洞（CVE）未接入**：需要 OSV API，属延伸项。

---

## 8. 实现与设计的差异

| 设计文档 | 实现 | 原因 |
| --- | --- | --- |
| 进度用 SSE | 前端 700ms 轮询 `/api/tasks/{id}` | 轮询在反向代理与容器网络下更稳，体验无差别，代码少一半 |
| 文件级 Facts 缓存（L2） | 未实现（只做 tar 级缓存） | 属于"更新跟踪"的一部分，按题目要求只交设计 |
| AI 单次调用 | 失败自动重试 1 次 + JSON 截断自救 | 实测 DeepSeek 在 1500 token 上限下会截断，重试后成功率明显提升 |

---

## 9. 许可

仅用于本次作业演示。仓库中的 `fixtures/trap-repo` 全部为虚构数据，
其中的"密钥"是随机生成的假值，不对应任何真实账号。