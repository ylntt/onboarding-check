# Git 接入体检工具 · 设计说明 (v1.0)

> 目标读者：我自己（实现依据）+ 评审（判断设计是否站得住）。
> 一句话定位：**输入一个公开 Git 仓库地址，30 秒内产出一份可执行的「接入就绪度体检报告」——有分数、有证据、有修复顺序。**

---

## 1. 目标与非目标

### 1.1 目标
1. 覆盖题面四类检测：文档/依赖/启动脚本完整度、Windows 专用脚本、硬编码路径、密钥与敏感信息。
2. 输出**可解释**评分：每一分都能追溯到 `规则ID + 文件:行 + 代码片段`。
3. 结论能直接指导动作：谁是阻塞项（P0）、要改几天、先改哪个。
4. 提供更新跟踪的完整设计（发现→增量→commit 溯源→兜底）。
5. AI 作为加分项，但**不参与硬判定**，且可降级。

### 1.2 非目标（明确写进 README，避免被当成缺陷）
- **不执行仓库代码**：不 `npm install`、不跑脚本、不构建。全部静态分析。
  → 因此「启动脚本完整度」评的是**静态可验证度**（文件在不在、命令对不对得上），不是“跑通”。
- 不做账号体系 / 不做多人协作 / 不做私有仓库（需要 OAuth，48h 内不划算，但预留 `GITHUB_TOKEN` 提升配额）。
- 不做全语言 AST 级分析。仅 Python 用 `ast` 抽 import（成本低收益高），其余语言用轻量 import 提取。

---

## 2. 总体架构

```
┌──────────────────────────────────────────────────────────┐
│  React + Vite (TS)                                        │
│  /            输入页        /r/:id   报告页               │
└───────────────┬──────────────────────────────────────────┘
                │ REST + SSE(进度)
┌───────────────▼──────────────────────────────────────────┐
│  FastAPI                                                  │
│  api/  analyze · reports · export · health                │
├──────────────────────────────────────────────────────────┤
│  pipeline/  编排 + 阶段进度 + 单飞锁                        │
├────────────┬────────────┬───────────┬────────────────────┤
│  acquire/  │  inventory/│ checkers/ │  score/            │
│  URL 解析  │  文件清点   │  6 个检测 │  权重+Gate+分档    │
│  API meta  │  类型/语言  │  器       │                    │
│  tarball   │  二进制嗅探 │           │                    │
│  解压缓存   │  排除规则   │           │                    │
├────────────┴────────────┴───────────┴────────────────────┤
│  store/   SQLite(reports, facts_cache, repos) + 磁盘 tar 缓存 │
├──────────────────────────────────────────────────────────┤
│  ai/      画像构建 · LLM 调用 · Schema 校验 · 证据回溯 · 降级 │
└──────────────────────────────────────────────────────────┘
```

**数据流**：`URL → RepoSnapshot(tree + files) → Facts[] → DimensionScores → Verdict + Report(AI 可选)`。

**为什么是 Python + React**：`ast`/字符串/熵/多语言清单解析在 Python 侧写起来最快；分析是 CPU 密集但单次任务毫秒到秒级，`asyncio.to_thread` 即可，无需 Celery。前端单独 Vite 构建，生产环境由 FastAPI 托管静态文件（**单容器，无 nginx**，降低部署失败率）。

---

## 3. 采集层 (acquire)

### 3.1 URL 解析与安全
支持形态：
- `https://github.com/{owner}/{repo}`
- `https://github.com/{owner}/{repo}/tree/{branch}`
- `https://github.com/{owner}/{repo}/tree/{branch}/{subdir}` （只分析子目录，加分细节）
- 结尾 `.git`、末尾 `/`、带 query 均容错

**SSRF 防护（硬性）**：域名白名单 `github.com`（预留 `gitlab.com`/`gitee.com` 开关）；拒绝带用户名密码的 URL；拒绝内网/回环地址；重定向最多 3 跳且每跳重新校验域名。

### 3.2 只发 2 个网络请求
| # | 请求 | 用途 | 备注 |
|---|---|---|---|
| 1 | `GET /repos/{o}/{r}` | default_branch、size、language、pushed_at、archived、license | 1 次 API 配额 |
| 2 | `GET codeload.github.com/{o}/{r}/tar.gz/refs/heads/{branch}` | 全量内容 | **不计 API 配额** |

> 关键决策：**不用 `git clone`，也不用逐文件调 API 取 raw**。未认证 API 60 次/小时，逐文件取内容必然先被限流；tarball 一次拿全部且不占配额。代价是拿不到 git 历史 → 历史泄露检测列为延伸目标（用 `git clone --filter=blob:none` 单独实现，默认关闭）。

**限额护栏**：仓库 API `size` > 120MB（约 1.2GB 解压）直接拒绝并给出提示；解压后总字节 > 300MB 或文件数 > 20000 截断并标 `truncated=true`；单文件 > 1MB 只记录元信息不扫描内容；`truncated` 会在报告里显著提示「结果不完整」。

### 3.3 缓存
- tar 包缓存：`cache/tar/{owner}__{repo}__{sha}.tar.gz`
- 元信息缓存：`cache/meta/{owner}__{repo}.json`（TTL 5 分钟）
- 命中 tar 缓存时分析时间可降到 < 1s，这也是更新跟踪增量的基础。

---

## 4. 清点层 (inventory)

产出 `FileEntry[]`：`{path, size, blobSha, lang, isBinary, category}`。

- **二进制嗅探**：先按扩展名黑名单（图片/字体/压缩包/模型权重/office），再对可疑文件读前 512 字节查 NUL 字节。
- **排除目录**：`node_modules, vendor, .git, dist, build, target, out, .next, __pycache__, .venv, site-packages, third_party, .idea, .vscode/extensions`
- **降权目录**（扫描但 severity 降级）：`test, tests, spec, __tests__, fixtures, testdata, examples, samples, docs, demo`
- **语言判定**：扩展名映射 + 特例（`Dockerfile`、`Makefile`、`*.gradle`、`*.csproj`）。
- `blobSha` 直接取自 GitHub tree API（tarball 里没有），因此**文件级缓存 key = `(blobSha, checkerVersion)`**，跨仓库复用（同 blob 在 fork 间共享，命中率很高）。

---

## 5. 六个检测器 (checkers)

统一输出结构 `Fact`：

```python
class Fact(BaseModel):
    id: str            # "SEC-003@src/llm.py:42"
    rule_id: str
    category: Literal["docs","deps","run","windows","paths","secrets"]
    severity: Literal["P0","P1","P2","INFO"]
    file: str
    line: int | None
    snippet: str       # 已脱敏，最多 160 字符
    impact: str        # 对"接入"的具体影响
    fix: str           # 可操作建议
    evidence_ref: str  # 供 AI 回溯校验
```

### 5.1 文档完整度 (docs, 权重 20)

| 规则 | 判定 | 严重度 |
|---|---|---|
| DOC-001 | 无 README（`README.md/.rst/.txt`、`docs/index.md`，大小写不敏感） | P0 |
| DOC-002 | README 有效正文 < 300 字符 | P1 |
| DOC-003 | 缺必需章节：安装 / 运行 / 配置(环境变量) / 测试（中英双语关键词表） | P1（每缺一项扣子项） |
| DOC-004 | 无任何代码块 | P2 |
| DOC-005 | 无 LICENSE | P2 |
| DOC-006 | 代码读取环境变量但无 `.env.example` | P1 |
| **DOC-007** | **文档-实现不一致**：README 代码块中的命令（`npm run x`/`pnpm x`/`make x`/`python x.py`/`docker compose up`）在 manifest 中不存在或目标文件缺失 | **P0** |
| DOC-008 | 无 CONTRIBUTING / 开发指南 | INFO |
| DOC-009 | README 引用的相对链接/图片不存在 | P2 |

> **DOC-007 是本项目的差异化点**：接入者踩坑最多的不是“没文档”，而是“文档写的命令跑不起来”。实现方式见 5.7 交叉校验。

### 5.2 依赖完整度 (deps, 权重 20)

清单识别：`package.json, pnpm-lock.yaml, yarn.lock, package-lock.json, requirements*.txt, pyproject.toml, Pipfile, poetry.lock, go.mod, go.sum, pom.xml, build.gradle(.kts), Cargo.toml, Gemfile, composer.json, *.csproj, vcpkg.json, conanfile.txt`

| 规则 | 判定 | 严重度 |
|---|---|---|
| DEP-001 | 有代码但无任何依赖清单 | P0 |
| DEP-002 | 有清单无 lockfile | P1 |
| **DEP-003** | **代码 import 了未声明的第三方包**（Python 用 `ast`，JS 用 `require/import` 正则，Go 用 `go.mod` 比对） | P0 |
| DEP-004 | 声明但未被任何代码引用（unused） | INFO |
| DEP-005 | 运行时版本未约束（无 `engines`/`.nvmrc`/`requires-python`/`.python-version`） | P2 |
| DEP-006 | 版本范围失控（`*`、`latest`、裸 `^0`）或 requirements 未 pin | P1 |
| DEP-007 | 直接依赖数 > 120 | INFO |
| DEP-008 | 引用私有 registry / 内部包（`@company/`、`--index-url` 内网源、`file:` 本地路径依赖） | P0 |
| DEP-009 | 已知高危依赖 (CVE) | *延伸目标*，走 OSV API |

> DEP-003 的难点在降噪：标准库/内置模块表 + `sys.path` 相对导入 + 同仓顶层包自引用必须排除，否则误报会把报告淹掉。

### 5.3 启动脚本完整度 (run, 权重 20)

| 规则 | 判定 | 严重度 |
|---|---|---|
| RUN-001 | 既无 scripts 也无任何启动说明 | P0 |
| RUN-002 | 有 start 语义但无标准入口（`start`/`dev`/`serve`） | P1 |
| **RUN-003** | **脚本断链**：script 或 Makefile 目标引用的文件/其它 script 不存在 | **P0** |
| RUN-004 | 无测试命令 | P2 |
| RUN-005 | 前端/编译型项目无 build 命令 | P1 |
| RUN-006 | 依赖外部服务（DB/Redis/MQ）但无 compose 或环境说明 | P1 |
| RUN-007 | 声明的入口文件不存在（`main`/`__main__.py`/`index.js`/`app.py`） | P0 |
| RUN-008 | 需要非标准全局工具（poetry/uv/bun/docker）但文档未说明 | P2 |

### 5.4 Windows 专用脚本 (windows, 权重 15)

| 规则 | 判定 | 严重度 |
|---|---|---|
| WIN-001 | **唯一的启动/构建入口是 Windows 脚本**（有 `run.bat` 无 `run.sh`/Makefile/pyproject script） | P0 |
| WIN-002 | 存在 Windows 辅助脚本且无跨平台等价物（`build.bat`、`clean.ps1`） | P1 |
| WIN-003 | manifest scripts 内联 Windows 命令：`set X=`、`%VAR%`、`copy/del/xcopy/move`、`cd /d`、`%~dp0`、`chcp`、`powershell -Command`、`taskkill`、`start ` | P1 |
| WIN-004 | 仅提供 MSVC 工程（`.sln/.vcxproj/.vcproj`），无跨平台构建路径 | P0 |
| WIN-005 | 脚本依赖本地编码（含 `chcp 936`、GBK 现象）或 CRLF 敏感 | P2 |
| WIN-006 | `.ps1` 存在但无 `Set-StrictMode`/执行策略说明，且 CI 只有 windows runner | INFO |

**分级依据不是数量，而是语义**：同样是 `.bat`，“辅助清理脚本”与“唯一安装入口”对「能否在 Linux/CI 上接入」的影响差一个数量级。
额外产出**反向检查**：`有 setup.bat 但无 setup.sh/Makefile` → 直接给「接入 Linux CI 会挂」的结论。

### 5.5 硬编码路径 (paths, 权重 10)

正则族：
- 盘符绝对路径 `[A-Za-z]:[\\/]`、`[A-Za-z]:\\\\`
- 用户目录 `/Users/[^/\s]+`、`/home/[^/\s]+`、`C:/Users`
- UNC `\\\\[A-Za-z0-9._-]+\\[A-Za-z0-9$._-]+`
- WSL `/mnt/[c-h]/`
- 环境变量式 `%USERPROFILE%`、`%APPDATA%`（说明代码只考虑 Windows 环境）
- `file:///`

三级降噪（决定这份报告能不能用）：
1. **路径语义分级**：命中在 `src/`、`app/`、`core/` → P1；在 `scripts/`、`config/`、CI → P1；在 `docs/`、`examples/`、`fixtures/` → INFO
2. **上下文排除**：注释行、README 中作为“Windows 用户请把项目放 C:\ 下”的说明、正则字面量、URL (`http://` 内的 `//` 不算 UNC)
3. **白名单常量**：`C:\Windows\Fonts`、`C:\Program Files` 之类仅在文档出现时忽略

输出附带改写建议：`pathlib.Path` / `os.path.expanduser` / `Path(__file__).parent` / `process.env` / `__dirname`。

### 5.6 密钥与敏感信息 (secrets, 权重 15)

**第一层：高置信令牌**
| 规则 | 模式 | 严重度 |
|---|---|---|
| SEC-001 | `-----BEGIN [A-Z ]*PRIVATE KEY-----` | P0 / **Gate** |
| SEC-002 | `AKIA[0-9A-Z]{16}`、`AKID[A-Za-z0-9]{13,}`、`LTAI[A-Za-z0-9]{12,}` | P0 / **Gate** |
| SEC-003 | `sk-[A-Za-z0-9_-]{20,}`、`sk-proj-`、`sk-ant-` | P0 / **Gate** |
| SEC-004 | `ghp_ / gho_ / ghu_ / ghs_ / github_pat_`、`xox[baprs]-`、`AIza[0-9A-Za-z_-]{35}` | P0 / **Gate** |
| SEC-005 | JWT（`eyJ...`.`eyJ...`.`...`）、`Bearer <20+ 字符>` | P1 |
| SEC-006 | 含密码连接串 `scheme://user:pass@host`（mysql/postgres/mongodb/redis/amqp） | P0 |

**第二层：弱信号 + 熵**
变量名匹配 `secret|token|password|passwd|pwd|api[_-]?key|access[_-]?key|private[_-]?key` 且有字面量赋值 → 需同时满足 **Shannon 熵 ≥ 4.0 且长度 ≥ 16** 才报（SEC-009, P2）。避免 `password = "123456"` 这种噪声与 `password = os.getenv(...)` 的误报。

**第三层：结构层面（对“接入”影响最大）**
| 规则 | 判定 | 严重度 |
|---|---|---|
| SEC-007 | `.env` / `.env.local` / `.env.production` 已入库 | P0 / **Gate** |
| SEC-008 | 无 `.gitignore` 或未覆盖 `.env*`、`*.pem`、`*.key`、`.aws/`、`.netrc`、`.npmrc` | P1 |
| SEC-010 | 密钥文件入库：`id_rsa`、`*.p12`、`*.pfx`、`*.jks`、`keystore`、`.npmrc`(含 token)、`.netrc`、`settings.xml`(含 password) | P0 / **Gate** |

降噪白名单（必须做，否则误报率会让报告失去可信度）：
`xxx`、`your_`、`<your>`、`YOUR_`、`changeme`、`example`、`dummy`、`placeholder`、`test`、`***`、`${...}`、`{{...}}`、`os.environ`、`process.env`、`getenv(`、`.env.example` 全文、GitHub 官方文档中的示例 token。

**输出规范**：值一律脱敏（保留前 4 + 后 2 + 长度，中间打码），附 sha256 前 8 位作为指纹（便于比对是否同一致命 key）。措辞固定为「疑似硬编码凭据，**应视为已泄露并立即轮换**，即使仓库已删除该文件，历史提交仍可被检索」——不谎称“已泄露”。

### 5.7 交叉校验器 (crosscheck) — 差异化能力

不单独成维度，但把结果注入 DOC/RUN 的严重度：

| 校验 | 做法 | 产出 |
|---|---|---|
| 文档 ↔ 脚本 | 从 README 代码块抽 `npm run X`、`pnpm X`、`make X`、`docker compose up`、`python X.py`，逐一验证 X 是否存在于 manifest / Makefile / 文件系统 | DOC-007 |
| 脚本 ↔ 文件 | 解析 `scripts` 值中的相对路径与嵌套调用，验证目标存在 | RUN-003 |
| 代码 ↔ 依赖 | import 集合 ± 标准库/内置表 ± 自引用 | DEP-003 |
| 环境变量 ↔ 示例 | 代码中 `getenv/os.environ/process.env` 的键集合 vs `.env.example` 的键集合 | DOC-006 + 缺失键清单 |
| Windows 入口 ↔ 跨平台入口 | 文件系统两侧数量对比 | WIN-001 |

这张表是我认为最能让评审记住的部分：**它把“规则命中”升级成“逻辑矛盾”**，而矛盾是接入者的真实痛点。

---

## 6. 评分模型 (score)

### 6.1 先 Gate，后分数
**一票否决（Gate）**：SEC-001/002/003/004/007/010 任一命中 → `verdict = BLOCKED`，总分照算但结论锁定「不可直接接入」，UI 顶部红色横幅优先于分数展示。
理由：真实凭据泄露不是“扣 15 分”的事，混在加权里会被其他优点抵消，属于设计错误。

### 6.2 维度分 = 子项通过率（不是拍脑袋扣分）
每个维度有 N 个子检查项，各有基础权重；每个子项状态 ∈ `pass / fail / na`。
```
s_dim = Σ(w_i · 1[pass_i]) / Σ(w_i · 1[status_i != na])
```
- `na`（不适用）**从分母里剔除**，同时降低 confidence；
- 同一 `rule_id` 在多文件重复出现只计一次 fail（按 ruleId 聚合），防止大仓库被同类问题扣爆。

### 6.3 总分与分档
```
score = 100 × Σ(w_dim × s_dim)     # 权重：docs 20 / deps 20 / run 20 / windows 15 / paths 10 / secrets 15
```

| 分数 | 结论 | 含义 |
|---|---|---|
| ≥ 85 | 🟢 可直接接入 | 小改即可上手 |
| 70–84 | 🟡 轻微修补 | 半天内可开工 |
| 50–69 | 🟠 需要改造 | 1–3 人天，先修 P0 |
| < 50 | 🔴 不建议直接接入 | 存在结构性阻塞 |
| 任意 | ⛔ BLOCKED | Gate 命中，先处理凭据 |

### 6.4 三个防虚高机制
1. **样本不足检测**：文件数 < 5 或有效代码文件 < 3 → 维度标 `insufficient`，总分显示区间而非点值，且结论最高只能给到「轻微修补」。
2. **confidence 徽章**：每维度显示 `适用子项/总子项`，让评审看见“这个分数有多可信”。
3. **纯文档/纯模型仓库**：切换评估模板（只评文档与结构），不动用代码类子项。

---

## 7. AI 层 (ai)

### 7.1 定位
**AI 不参与硬判定，只做「第二意见 + 行动计划」**。UI 上规则结论与 AI 建议并排展示，**分歧显式标红**（例如规则判 BLOCKED 但 AI 说“风险可控” → 展示分歧，以规则为准）。这是我认为比“让 AI 打个分”更专业的地方。

### 7.2 输入：结构化画像，不是源码
不把仓库丢进上下文（成本 + 幻觉 + 上限）。只送：
```json
{
  "repo": {"name","langs","size_kb","file_count","has_readme","readme_excerpt": "≤2000 字"},
  "manifests": {"package.json": {...scripts,deps 摘要}},
  "facts_summary": [{"rule_id","severity","count","sample_file"}],
  "evidence_index": {"DOC-007@README.md:31": "npm run dev(不存在)", ...}
}
```
画像总 token 预算 ≤ 6k，可预测成本。

### 7.3 输出：JSON Schema 约束
```json
{
  "executive_summary": "≤120 字",
  "onboarding_estimate": {"days_min": 1, "days_max": 3, "reason": "..."},
  "top_risks_ranked": [{"evidence_id": "SEC-003@...", "why_it_matters": "..."}],
  "fix_plan": [{"day": 1, "tasks": ["..."]}],
  "confidence": "high|medium|low",
  "caveats": ["..."]
}
```

### 7.4 三道防幻觉
1. **封闭证据集**：`top_risks_ranked` 的 `evidence_id` 必须来自传入的 `evidence_index`，prompt 明确「禁止提出索引外的问题」。
2. **生成后回溯校验**：逐条比对 `evidence_id`，不存在则丢弃该条，并累计 `ai_hallucination_blocked = N`，UI 显示「AI 引申无据，已拦截 N 条」。被拦截的原文写入日志（AI_USAGE.md 素材）。
3. **二次自检**：同一模型低温度复核「每条结论能否在给定证据中找到对应」，不通过则该条降级为“建议”。

### 7.5 降级与缓存
- 超时 20s / 无 key / 限流 / 校验失败率 > 50% → 走模板生成（基于规则事实拼装摘要与修复顺序），UI 标 `ai_status: fallback | disabled`，报告主体不受影响。
- 缓存 key = `sha256(profile + prompt_version + model)`，同一 commit 二次访问零成本。
- Provider：OpenAI 兼容协议（`base_url` + `api_key` + `model` 全走环境变量），默认指向 `deepseek-chat`，可换任何兼容端点。

---

## 8. 更新跟踪设计（README 必含章节）

### 8.1 怎么发现更新
| 通道 | 做法 | 适用 |
|---|---|---|
| 主动（主） | GitHub push webhook → `POST /api/webhook/github`，校验 `X-Hub-Signature-256`，比对 `after` 与报告 `base_commit` | 长期跟踪 |
| 轮询（备） | `GET /repos/{o}/{r}/commits?per_page=1` + `If-None-Match: <etag>`，304 **不计配额**；或 `HEAD` codeload 取 `Last-Modified` | 无 webhook 权限时 |
| 手动 | 报告页「重新体检」按钮 → 走同一增量链路 | 演示 |

判定：`head_sha != report.base_commit` → 有更新。轻量探测 1 次请求，不下载 tar。

### 8.2 怎么避免全量重算
三级缓存，逐级命中即短路：

| 级别 | Key | 效果 |
|---|---|---|
| L1 tar 包 | `{owner}__{repo}__{sha}.tar.gz` | 同 commit 再分析 < 1s |
| L2 文件级 Facts | `(blob_sha, checker_version)` | **只对 diff 中的新增/变更文件跑 checker**；删除文件从索引移除；未变文件复用事实 |
| L3 维度聚合 | 每次 O(文件数) 线性重算（本就是毫秒级，不值得做增量） | 保证一致性，避免增量状态腐化 |

规则改版时 `checker_version` 自增，L2 自动整体失效——**用版本号换正确性，不做局部失效推断**，这是有意的取舍。

### 8.3 报告如何标注 commit
报告头固定渲染一条溯源带：
```
基于 main@a1b2c3d · 提交于 2026-02-11 09:14 · 分析于 2026-02-12 10:02
规则集 v1.4.0 · 工具 v0.3.1 · 完整度 98%（截断 2 个超大文件）
```
- 报告 **append-only**：每次分析生成新版本，`diff_from` 指向上一次；
- 支持「版本对比」视图：分数变化 + 新增/已修复风险（延伸目标）。

### 8.4 失败与限流兜底
| 场景 | 处理 |
|---|---|
| 并发重复请求 | 单飞锁（`asyncio.Lock` per repo），同 repo 只跑一个分析，其余等待结果 |
| API 限流 | 读 `X-RateLimit-Remaining` / `Retry-After`，指数退避（1→2→4→8s，上限 3 次）；`GITHUB_TOKEN` 池轮换（配置多个时） |
| 仓库不存在/转私有/被删 | `status = unavailable`，保留历史报告并显示原因，不删数据 |
| 下载后校验失败 | 校验 tar 可解压 + 文件数 > 0，失败则回退上一份可用报告 |
| LLM 失败 | 见 7.5，绝不影响规则报告生成 |
| 超时 | 每阶段独立超时（采集 20s / 扫描 30s / AI 20s），超时阶段标记 `degraded` 而非整份失败 |
| **失败绝不覆盖历史报告** | 报告表 append-only，`latest` 由 `created_at` 决定 |

---

## 9. API 设计

```
POST /api/analyze            {url, force?}            → {task_id, repo_key}
GET  /api/tasks/{id}/events  SSE: stage/progress/log → data: {...}
GET  /api/reports/{id}       完整报告 JSON
GET  /api/reports/{id}/export?format=md|json
GET  /api/repos/{owner}/{repo}/reports               历史版本列表
POST /api/webhook/github     更新发现入口
GET  /api/health
```

SSE 阶段：`fetching → listing → scanning(done/total) → scoring → ai → done`，前端据此做逐段揭示动画（也让“分析中”有真实反馈）。

---

## 10. 前端设计

**页面 1 `/` 输入页**
- 大 URL 输入框 + 粘贴即校验（实时显示解析出的 owner/repo）
- 3 个示例仓库一键填充（其中一个是自建「陷阱仓」，保证演示效果拉满）
- 最近分析记录（分数、commit、时间）

**页面 2 `/r/:id` 报告页**（信息层级从上到下）
1. **结论横幅**：Gate 命中红色优先；否则四档色带 + 一句话结论 + 预计改造工时
2. **分数区**：环形总分 + 六维条形（带 confidence 徽章）+ 与上次分析的分数变化
3. **P0 阻塞清单**：默认折叠展开，每项 `严重度 | 规则 | 文件:行 | 影响 | 修复建议 | 一键复制修复指引`
4. **分类 Tab**：六类明细表，支持严重度过滤/搜索/仅看代码文件
5. **AI 建议区**：摘要 + 人天估计 + 按天修复计划；底部小字「已拦截 N 条无据引申」，与规则结论分歧时并排显示
6. **证据抽屉**：点击任一条目 → 侧滑显示代码片段（语法高亮 + 上下文 3 行 + 脱敏标记）
7. **导出**：Markdown（可直接贴 PR/issue）、JSON（机器可读）、复制分享链接
8. **溯源带**：commit / 时间 / 规则版本 / 完整度

技术选型：Vite + React + TS + Tailwind + Recharts（环形/条形足够，不引 ECharts 省体积）+ 自写轻量语法高亮（避免大依赖）。

**视觉原则**：「体检报告」而不是「后台 dashboard」——留白、单色主色 + 严重度色（红/橙/灰）、数字大字排版。

---

## 11. 存储

SQLite（WAL），三张表：
```sql
repos      (id, owner, name, default_branch, last_seen_sha, etag, updated_at)
reports    (id, repo_id, base_commit, base_branch, commit_date, created_at,
            ruleset_version, tool_version, score, verdict, status, payload_json, diff_from)
facts_cache(blob_sha, checker_version, facts_json, PRIMARY KEY(blob_sha, checker_version))
```
报告 `payload_json` 存全量结果（报告自包含，规则升级可重放对比）。tar 缓存放磁盘 `cache/tar/`，带 LRU 清理（上限 2GB）。

---

## 12. 安全与合规

- **不执行被检仓库任何代码**（README 显著声明）——这既是安全边界也是免责依据。
- SSRF 白名单 + 重定向逐跳校验。
- 输出脱敏：密钥值永不完整回传前端；日志同样脱敏。
- 上传/解压防穿越：tar 解压拒绝 `../`、绝对路径、符号链接；限制解压总量。
- 网页 XSS：所有代码片段按纯文本渲染（React 默认转义），不 `dangerouslySetInnerHTML`。
- 公共部署时：IP 维度限流（10 次/小时）+ 请求体积上限。

---

## 13. 目录结构

```
git-onboarding-check/
├─ DESIGN.md
├─ README.md                 # 含更新跟踪设计 + 局限声明
├─ AI_USAGE.md
├─ docker-compose.yml
├─ Dockerfile                # 多阶段：node 构建前端 → python 运行
├─ backend/
│  ├─ pyproject.toml
│  └─ app/
│     ├─ main.py             # FastAPI 入口 + 静态托管
│     ├─ api/                # analyze, reports, export, webhook, health
│     ├─ pipeline.py         # 编排 + SSE 进度 + 单飞锁
│     ├─ acquire/            # url.py(解析/白名单), github.py, tarball.py, cache.py
│     ├─ inventory/          # classify.py, binary.py, exclude.py
│     ├─ checkers/           # docs.py deps.py run.py windows.py paths.py secrets.py crosscheck.py
│     ├─ rules/              # 规则即数据：常量表 + ruleset_version
│     ├─ score/              # weights.py, gate.py, verdict.py
│     ├─ ai/                 # profile.py, client.py, schema.py, validate.py, fallback.py
│     ├─ store/              # db.py, models.py, migrate.py
│     └─ export/             # markdown.py
├─ frontend/                 # Vite + React + TS + Tailwind
├─ fixtures/
│  ├─ trap-repo/             # 自建「陷阱仓」：故意集齐全部问题类型
│  └─ golden/                # 期望结果快照（ruleId + 文件 + 行）
└─ tests/                    # pytest：checker 单测 + 端到端 golden + 回归
```

---

## 14. 测试策略

| 层 | 手段 |
|---|---|
| 规则单测 | 每个 checker 直接喂内存文件字典，断言 ruleId 集合与严重度 |
| **陷阱仓 golden** | 自建仓库**故意集齐**：唯一 Windows 入口、`C:\data\input`、假 `sk-` key、`.env` 入库、README 命令与 scripts 不符、断链脚本 → 断言检出集合完全一致（防回归） |
| 真实仓库核对 | 挑 3–5 个典型公开仓库人工核对（含 Windows-only 工具类、含 secret 的 demo 仓），统计精确率，据此调阈值 |
| 降噪专项 | 专门准备“应当不报”的样本（`.env.example`、`os.getenv`、fixtures 里的假 key、docs 里的 `C:\Program Files`）→ 误报回归 |
| 端到端 | `httpx` + 本地 tar fixture，不打真实网络（CI 稳定） |

> 我认为取舍最重的不是覆盖率数字，而是**误报率**：一份 200 条命中里 150 条是噪声的报告，等于零价值。所以 golden 里专门有「不应报」断言。

---

## 15. 里程碑（48h）

| 时段 | 交付 | 验收标准 |
|---|---|---|
| H0–2 | 骨架：FastAPI + Vite + docker compose + 采集链路 | 输入 URL 能拿到文件树并打印 |
| H2–9 | 六个 checker（规则优先，先粗后精）+ 单测 | 陷阱仓能出全部命中 |
| H9–13 | 评分：Gate + 子项通过率 + 分档 + 聚合去重 | 分数可追溯，na 处理正确 |
| H13–18 | 报告页可视化 + 导出 MD/JSON | 一屏能读懂结论 |
| H18–22 | AI 层 + 三重校验 + 降级 + 分歧展示 | 拔掉 key 仍完整可用 |
| H22–30 | 数据准备：陷阱仓完善、3–5 真实仓库核对、调阈值降噪 | 误报率可接受 |
| H30–38 | README（含更新跟踪）+ AI_USAGE.md + 录屏 + 部署验证 | 干净机器 `docker compose up` 即跑 |
| H38–48 | buffer / 延伸（CVE、历史泄露、版本对比） | — |

---

## 16. 关键取舍（可能被挑战，先自答）

| 取舍 | 选择 | 理由 |
|---|---|---|
| clone vs tarball | tarball | API 配额 60/h，clone 慢且需 git 环境；代价是丢 git 历史 |
| 是否执行代码 | 不执行 | 安全 + 速度；「静态可验证度」是我对题面「完整度」的解释，并写进局限 |
| AST vs 正则 | 混合（Python AST，其余正则 + 上下文降噪） | 全语言 AST 在 48h 内不可行，收益也不成比例 |
| AI 是否打分 | 不打 | 幻觉不可控，且会让分数失去可追溯性；AI 做行动建议更安全也更有价值 |
| 增量粒度 | 文件级（blob sha） | 行级增量成本远超收益 |
| 规则改版 | 全局失效重建 | 局部失效推断容易产生“陈旧事实”腐化，宁可慢一点 |

---

## 17. 交付清单

- [ ] 可运行代码（docker compose 一条命令起）
- [ ] README：功能、架构、**更新跟踪设计**、局限、本地运行
- [ ] AI_USAGE.md：工具清单、用法、**至少 1 条「AI 答错并被发现」记录**（含错误原文 / 如何发现 / 如何修正）
- [ ] DESIGN.md（本文）
- [ ] 陷阱仓 fixture（同时是演示用例）
- [ ] 演示录屏 / GIF
- [ ] 待你推送的 GitHub 仓库（本地已 init + 提交历史）

---

## 18. 待确认（实现前）

1. LLM key：请提供 `base_url` / `model` / `api_key`（OpenAI 兼容即可，默认按 `deepseek-chat` 写）。
2. 是否有 `GITHUB_TOKEN`（可选，提升配额到 5000/h，不影响功能）。
3. 界面语言：默认中文，需要英文版可加 i18n（低优先）。