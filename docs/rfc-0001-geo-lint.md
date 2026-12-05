# `geo-lint` 技术设计文档（RFC-0001）

> **文档修订：** Rev.4（变更见 18.2；注意：文档修订号与产品版本 v0.1/v0.2/v0.3 无关）
> **状态：** Draft / 待评审
> **更新日期：** 2026-12-01
> **定位：** 面向开发者的确定性 AI 可读性与信号质量静态分析 Linter
> **核心理念：** Zero LLM Cost · Deterministic · Rule-First · CI/CD Native
> **命名：** PyPI 包 `geo-lint-ai` · Python 模块 `geolint_ai` · CLI 命令 `geo-lint`（见决策 D1）

---

## 目录

1. [背景与项目定位](#1-背景与项目定位)
2. [术语表](#2-术语表)
3. [系统架构设计](#3-系统架构设计)
4. [分析流水线（Pipeline）详解](#4-分析流水线pipeline详解)
5. [核心检测指标与规则规范](#5-核心检测指标与规则规范)
6. [数据模型](#6-数据模型)
7. [配置与预设体系](#7-配置与预设体系geolinttoml)
8. [CLI 交互设计](#8-cli-交互设计)
9. [输出格式规范](#9-输出格式规范)
10. [CI/CD 集成](#10-cicd-集成)
11. [确定性保障](#11-确定性保障)
12. [技术栈与项目目录结构](#12-技术栈与项目目录结构)
13. [测试策略](#13-测试策略)
14. [性能与资源预算](#14-性能与资源预算)
15. [风险、局限与已知取舍](#15-风险局限与已知取舍)
16. [演进路线图](#16-演进路线图roadmap)
17. [设计决策记录](#17-设计决策记录原待决问题)
18. [附录](#18-附录)

---

## 1. 背景与项目定位

### 1.1 解决什么问题

现代网站普遍针对人类视觉体验和传统搜索引擎（SEO）进行了优化，但在生成式引擎（GEO / AI Search）和 RAG（检索增强生成）链路中，网页往往在**数据摄取（Ingestion）阶段**就已严重失真：

| 失真类型 | 现象 | 对 AI 链路的影响 |
| --- | --- | --- |
| **客户端渲染空壳** | 轻量级 AI 抓取器不执行 JS，只拿到 `<div id="root"></div>` | 核心正文与 JSON-LD 完全丢失，页面在 AI 搜索中"隐身" |
| **信噪比过低** | 导航、Cookie 弹窗、页脚、推荐位远多于正文 | 正文语义向量被样板文本稀释，检索召回率下降 |
| **结构坍塌** | `div + CSS Grid` 伪造的表格、错乱的标题层级 | HTML→Markdown 后行列对应关系与文档大纲丢失 |
| **RAG 切片截断** | 固定 Token 长度切片 | 表格、代码块被腰斩，或产生脱离标题上下文的孤立废块 |

这些问题有一个共同点：**它们都是可被确定性检测的前端工程缺陷**，不需要 LLM 判断。

### 1.2 核心定位

将 GEO 还原为**数据质量（Data Quality）工程问题**。提供类似 `eslint` / `ruff` 的开发体验：

* 在本地开发时一条命令看到"AI 眼中的页面"；
* 在 CI/CD 阶段拦截破坏 AI 可读性的前端改动（例如某次重构把 SSR 改成了 CSR）；
* 每一条告警都有稳定的 Rule ID、可复现的计算逻辑、明确的阈值与定位证据。

### 1.3 目标用户与典型场景

| 用户 | 场景 | 典型用法 |
| --- | --- | --- |
| 前端 / 全栈工程师 | 改版后自查 | `geo-lint ./dist/index.html --dump-md` |
| 文档站维护者 | 文档 CI 强卡点 | `geo-lint 'site/**/*.html' --profile strict` |
| 平台 / DevOps | GitHub Code Scanning | `--format sarif` + 官方 Action |
| 增长 / SEO 工程师 | 线上页面巡检 | `geo-lint https://example.com/pricing --render` |

### 1.4 目标（Goals）

* **G1：** 零 LLM 调用、零网络依赖（本地文件模式下）完成全部核心检测。
* **G2：** 同一输入 + 同一版本 + 同一配置 ⇒ 字节级一致的 JSON 输出（默认不含耗时等易变字段，见第 11 节）。
* **G3：** 本地单页分析 P95 < 1s（不含 `--render`），可安全放入 pre-commit / CI。
* **G4：** 默认安装不引入浏览器依赖；浏览器能力以 extra 形式按需安装。
* **G5：** 输出可被机器消费（JSON / SARIF），可接入 GitHub Code Scanning。

### 1.5 非目标（Non-Goals）

* **不做 AI 文案生成或关键词堆砌建议。**
* **不依赖 LLM API 打分**（避免高成本、慢响应与结果不可复现）。
* **不输出单一"GEO 总分"**——只输出指标与规则告警，避免玄学排名。
* **不承诺"满分即被引用"**——`geo-lint` 解决的是"AI 读得懂"的必要条件，而非全网品牌权威度。
* **不做全站爬虫**（v0.x 范围内）——输入是单个 URL、文件或文件 glob，站点级遍历交给 sitemap 工具或用户脚本。
* **不做安全防御 / 反爬建议**——Pre-flight 只关注"误封合规 AI 搜索爬虫"。

---

## 2. 术语表

| 术语 | 定义 |
| --- | --- |
| **Raw HTML** | 不执行 JS、通过纯 HTTP 或本地文件拿到的原始 HTML |
| **Rendered HTML** | Playwright 执行 JS 并等待网络空闲后序列化的 DOM |
| **Cleaned DOM** | 移除 `script/style/svg/noscript/template/iframe` 及显式隐藏元素后的 DOM |
| **Main Text（$T_{main}$）** | `trafilatura` 从 Cleaned DOM 中抽取的正文 |
| **All Visible Text（$T_{all\_visible}$）** | Cleaned DOM 中 `<body>` 下的全部文本节点 |
| **Page Markdown** | 对 Cleaned DOM 的 `<body>` 执行 `markdownify` 的结果，用于保真度检测 |
| **Main Markdown** | 正文区域的 Markdown，用于 RAG 切片模拟与 `--dump-md` |
| **Chunk** | 切片模拟器输出的一个 Token 窗口 |
| **Token** | 使用 `tiktoken` 指定编码（默认 `o200k_base`）计数的单位 |
| **Diagnostic** | 一条规则告警，含 Rule ID、级别、消息、度量值、阈值、证据与定位 |
| **Profile** | 一组预设阈值与切片参数的命名集合 |

---

## 3. 系统架构设计

为解决传统爬虫工具"依赖重、易撞 WAF、难以复用"的痛点，系统采用**三层解耦架构**。核心引擎保持纯函数特性：**输入是字节与配置，输出是 Report 对象**，不做任何 I/O。

### 3.1 架构总览

```mermaid
flowchart LR
    subgraph Inputs["输入与采集层"]
        U[URL] --> H[HTTP Fetcher<br/>httpx]
        F[本地文件 / Glob] --> L[Local Fetcher]
        S[Stdin] --> L
        U -. --render .-> B[Browser Fetcher<br/>Playwright 可选]
        H --> P[Preflight Fetch<br/>robots.txt / llms.txt]
    end

    subgraph Core["核心分析引擎 geolint_ai.core（纯函数）"]
        D[Document 解析<br/>BeautifulSoup] --> X[Extractor<br/>trafilatura]
        D --> M[Converter<br/>markdownify]
        X --> C[Chunker<br/>tiktoken]
        D & X & M & C --> E[Rule Engine]
    end

    subgraph Outputs["输出与集成层"]
        E --> R1[Rich 终端]
        E --> R2[JSON]
        E --> R3[SARIF]
        E --> R4[--dump-md / --dump-chunks]
    end

    H & L & B & P --> D
```

### 3.2 分层职责

#### 3.2.1 输入与采集层（`geolint_ai.fetchers`）

| Fetcher | 触发条件 | 职责 | 产出 |
| --- | --- | --- | --- |
| `HttpFetcher` | 位置参数为 `http(s)://` | `httpx` 同步 GET，跟随重定向，解码 | `FetchResult(raw_html, final_url, status, headers, elapsed_ms)` |
| `LocalFetcher` | 位置参数为文件路径 / glob | 读取文件，按 BOM → `<meta charset>` → UTF-8 顺序解码 | `FetchResult(raw_html, path)` |
| `StdinFetcher` | `--stdin` 或位置参数为 `-` | 读取标准输入 | 同上 |
| `BrowserFetcher` | `--render`（需 `[browser]` extra） | 启动 Chromium headless，`wait_until="networkidle"`，序列化 DOM | `rendered_html` |
| `PreflightFetcher` | URL 模式，或本地模式显式传 `--site-url` | 获取 `/robots.txt`、`/llms.txt` | `PreflightResult` |

**本地文件 → URL 路径映射：** 本地模式下 robots 判定需要知道页面对应的 URL 路径。规则：若传入 `--site-root dist`，则 `dist/docs/api.html` 映射为 `/docs/api.html`（`index.html` 映射为所在目录 `/docs/`）；未传 `--site-root` 时只检查 `/`。

**HTTP 抓取默认参数：**

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `timeout` | 15s（connect 5s） | 超时视为运行时异常，退出码 `2` |
| `max_redirects` | 5 | |
| `max_body_bytes` | 10 MiB | 超出则截断并产出 `W000`（见 5.6） |
| `user_agent` | `geo-lint/<version> (+https://github.com/<org>/geo-lint)` | 可通过 `--user-agent` 覆盖 |
| `http2` | 关闭 | 避免额外依赖 `h2` |

> **关于 UA 模拟：** 提供 `--user-agent oai-searchbot` 等预设别名（展开为对应真实 UA 字符串），仅用于**测试自己的站点**对 AI 爬虫的响应差异（如 WAF 是否返回挑战页）。文档中需明确声明此用途边界。

**WAF / 挑战页识别：** 若响应状态为非 2xx，或状态为 `403/429/503` 且正文命中 Cloudflare / Akamai 挑战页特征（如 `cf-chl`、`Just a moment...`），产出 `E003 fetch-blocked`，并**跳过全部内容规则**（对挑战页 / 错误页跑内容规则只会产生误导性告警）。网络层失败（DNS、超时、TLS）不属于 `E003`，而是运行时异常（退出码 `2`）。

#### 3.2.2 核心分析引擎（`geolint_ai.core`）

* **前置检查器（Pre-flight）：** 解析 `robots.txt`（使用 `protego`，支持 Google 规范的通配符与 `$` 结尾匹配）与 `llms.txt`。
* **文档解析（Document）：** 使用 `BeautifulSoup(html, "html.parser")` 构建 DOM。选择 `html.parser` 而非 `lxml` 是因为前者提供 `sourceline / sourcepos`，可将告警定位到源文件行号（SARIF 必需）。
* **提取与转换器（Extractor & Converter）：** `trafilatura` 抽取正文；`markdownify` 执行 HTML→Markdown（ATX 标题风格）。
* **切片模拟器（Chunking Simulator）：** 基于 `tiktoken` 模拟 RAG 切片。
* **规则引擎（Rule Engine）：** 按依赖拓扑调度规则，输出标准化 `Diagnostic` 对象（Pydantic v2 模型）。

#### 3.2.3 输出与集成层（`geolint_ai.reporters`）

* **Rich 终端报告：** 默认交互输出，按严重级别分组展示 Rule ID、消息与定位证据。
* **视角透视模式：** `--dump-md`、`--dump-chunks`、`--dump-text`，所见即所得地查看 AI 眼中的页面。
* **机器可读格式：** `--format json`（供 API / SaaS / 仪表盘复用）与 `--format sarif`（接入 GitHub Code Scanning）。

### 3.3 关键设计原则

1. **Core 无 I/O：** `geolint_ai.core` 和 `geolint_ai.rules` 不得 import `httpx`、`playwright`、`pathlib` 写操作。这让引擎可以被嵌入 Web 服务、Jupyter、或未来的 WASM 版本。
2. **Lazy 计算：** `AnalysisContext` 上的派生数据（Markdown、Chunks、Token 数）使用 `functools.cached_property` 惰性计算；被 `ignore` 的规则不会触发其依赖的昂贵计算。
3. **规则即插件：** 每条规则是一个实现 `Rule` 协议的类，通过注册表登记；v0.3 起支持 `entry_points` 第三方规则。
4. **能力感知：** 规则声明自己需要的能力（`needs_url`、`needs_render`），缺失时以 `skipped` 状态记录在报告中，而不是静默跳过。

---

## 4. 分析流水线（Pipeline）详解

### 4.1 执行时序

```text
1. 解析 CLI 参数 & 加载配置（CLI > .geolint.toml > Profile > 内置默认）
2. 对每个 Target：
   2.1 Fetch raw_html                         （失败 → 记录 RuntimeError，继续下一个 Target）
   2.2 若 URL 模式或 --site-url：Fetch robots.txt / llms.txt（按 origin 缓存，同站点只拉一次）
   2.3 若 --render：Fetch rendered_html
   2.4 构建 AnalysisContext（不可变）
   2.5 Rule Engine：按启用规则集执行 → List[Diagnostic] + Metrics
   2.6 应用 severity 覆盖、Profile 升级、inline suppression
3. 汇总 Report → Reporter 输出
4. 根据 --fail-on 计算退出码
```

### 4.2 DOM 清洗规则（Cleaned DOM）

按以下顺序处理，所有规则对 SNR 分子分母一致生效：

1. 删除标签：`script`、`style`、`svg`、`noscript`、`template`、`iframe`、`canvas`、`object`、`embed`。
   * **例外：** `<script type="application/ld+json">` 在删除前先被抽取到 `ctx.jsonld_blocks`。
2. 删除显式隐藏元素：带 `hidden` 属性、`aria-hidden="true"`、内联 `style` 包含 `display:none` / `visibility:hidden` 的元素。
3. 删除 HTML 注释。
4. 文本节点归一化：连续空白折叠为单个空格。

> **已知局限：** 通过外部 CSS class 隐藏的元素（如 `.sr-only`、`.modal{display:none}`）无法在静态模式下识别，会被计入 $T_{all\_visible}$。`--render` 模式下可通过 Playwright 的 `isVisible()` 精确过滤（v0.2）。

### 4.3 正文抽取与 Markdown 生成

| 产物 | 生成方式 | 用途 |
| --- | --- | --- |
| `main_text` | `trafilatura.extract(html, output_format="txt", include_tables=True, include_comments=False, deduplicate=False)` | SNR 分子、CSR 判定、事实密度 |
| `main_markdown` | `trafilatura.extract(..., output_format="markdown", include_tables=True, include_links=False)` | RAG 切片、`--dump-md` |
| `page_markdown` | `markdownify(cleaned_body, heading_style="ATX", bullets="-", code_language_callback=...)` | 表格保真度、`--dump-md --md-source body` |

> **为什么切片基于正文而非全页：** 主流 RAG 摄取方案（Firecrawl `onlyMainContent`、Jina Reader 等）默认先做 Readability 式正文抽取再转 Markdown，用正文切片更贴近真实链路。可通过 `[chunking] source = "body"` 切换。

**自动回退（决策 D3）：** trafilatura 针对文章类页面设计，在定价页、落地页上可能只抽到很少内容。若 `Tokens(main_text) / Tokens(all_visible_text) < 0.30`（`[chunking] main_fallback_ratio`），且 `Tokens(all_visible_text) ≥ 200`，切片来源自动回退为 `body`，并在报告中记录 `metrics.chunk_source = "body"` 与回退原因（终端输出中给出提示）。该回退只影响切片，不影响 SNR 计算——SNR 偏低本身仍会由 `W002` 报告。CSR 空壳页面（`all_visible` 很少）不回退。

### 4.4 切片模拟器

**策略（`chunk_strategy`）：**

| 策略 | 说明 | 用途 |
| --- | --- | --- |
| `fixed`（默认） | 纯 Token 滑动窗口：步长 = `chunk_size - chunk_overlap`，不考虑任何边界 | 模拟最朴素的切片器，暴露最坏情况 |
| `markdown` | 先按 Markdown 标题切分为段落块，块内再按 `fixed` 切分；每块继承最近一级标题路径 | 模拟 LangChain `MarkdownHeaderTextSplitter` 一类的结构感知切片器 |

**算法（`fixed`）：**

```python
def chunk(text: str, enc: Encoding, size: int, overlap: int) -> list[Chunk]:
    ids = enc.encode(text, disallowed_special=())
    stride = size - overlap
    chunks = []
    for i, start in enumerate(range(0, max(len(ids) - overlap, 1), stride)):
        window = ids[start : start + size]
        chunks.append(Chunk(index=i, token_start=start,
                            token_end=start + len(window),
                            text=enc.decode(window)))
    return chunks
```

* 约束：`0 <= chunk_overlap < chunk_size`，否则配置校验失败（退出码 `2`）。
* 末尾不足一个窗口的残片保留为最后一个 Chunk。
* Token 边界可能切开多字节 UTF-8 字符，`decode` 时使用 `errors="replace"`；为保证确定性，不做额外修正。

---

## 5. 核心检测指标与规则规范

采用 **Rule-First（规则优先）** 设计：每条告警均对应明确的 Rule ID、计算逻辑与默认阈值；指标（Metrics）即使未触发告警也会写入 JSON 报告，便于做趋势监控。

### 5.0 Rule ID 命名约定

* 前缀表示**默认级别**：`E` = Error、`W` = Warning、`I` = Info。级别可被配置覆盖，但 ID 永不改变。
* 编号一经发布不得复用；废弃规则保留 ID 并标记 `deprecated`。
* 每条规则同时有一个 kebab-case 名称（如 `low-snr`），配置中两者均可引用。

### 5.1 前置门禁检查（Pre-flight Checks）

**目的：** 防止网站因配置失误误封合规 AI 搜索引擎（而非用于安全防御）。

**执行条件：** URL 模式自动执行；本地 / Stdin 模式仅在传入 `--site-url https://example.com` 时执行，否则标记为 `skipped`。

#### 5.1.1 robots.txt 检测

将 AI 爬虫分为两类，**区别对待**：

| 类别 | 默认列表（可配置） | 被封禁时 |
| --- | --- | --- |
| **AI 实时检索 / 搜索类**（决定能否出现在 AI 搜索结果中） | `OAI-SearchBot`、`ChatGPT-User`、`Claude-SearchBot`、`Claude-User`、`PerplexityBot`、`Perplexity-User` | `E002`（Error） |
| **传统搜索引擎**（同时为 AI Overviews、Copilot 等提供数据，决策 D4） | `Googlebot`、`Bingbot` | `E002`（Error），消息注明"影响传统搜索及 Google AI Overviews / Microsoft Copilot"；可通过 `search_engines = []` 整组关闭 |
| **训练类**（决定内容是否进入模型训练语料） | `GPTBot`、`ClaudeBot`、`Google-Extended`、`Applebot-Extended`、`CCBot`、`Meta-ExternalAgent` | `I003`（Info，仅提示） |

> 注：`Google-Extended`、`Applebot-Extended` 不是真实爬虫，只是 robots.txt 中用于控制训练用途的 token，检测逻辑相同。

> 封禁训练类爬虫是合理的商业选择，`geo-lint` 不将其视为错误；但需提示用户：部分厂商的训练与检索爬虫共享配置时可能产生连带影响。

**判定逻辑：**

```text
对每个 bot ∈ search_bots ∪ search_engines：
    blocked_paths = [p for p in (target_path, "/") if not robots.can_fetch(p, bot)]
    若 blocked_paths 非空 → 产出 E002，evidence 包含：bot 名、命中的 robots 规则行号与原文
```

* `robots.txt` 返回 `4xx` → 视为全部允许（符合 RFC 9309）。
* `robots.txt` 返回 `5xx` 或超时 → 按 RFC 9309 视为**全部禁止**，产出 `E002` 并在消息中注明原因是"robots.txt 不可达"（这可能是临时故障，消息中提示重试）。
* 证据中需给出 `robots.txt` 中匹配到的具体 `User-agent` 组与 `Disallow` 行及其行号。`protego` 只返回允许 / 禁止，不暴露命中的规则行，因此需要在 `rules/preflight.py` 中额外实现一个仅用于**证据定位**的轻量解析器（判定结果仍以 `protego` 为准）。

#### 5.1.2 llms.txt 检测

请求 `<origin>/llms.txt`，按 [llmstxt.org](https://llmstxt.org) 约定做**轻量**结构校验：

| 检查项 | 不满足时 |
| --- | --- |
| HTTP 200 | `I001`（missing） |
| 内容不是 HTML（不含 `<html` / `<!doctype`，排除 SPA 兜底路由返回 index.html 的情况） | `I001`（invalid：疑似 SPA fallback） |
| 首个非空行以 `# ` 开头（H1 项目名） | `I001`（invalid：缺少 H1） |
| 至少包含一个 Markdown 链接 `[text](url)` | `I001`（invalid：无链接列表） |

### 5.2 指标一：JS 渲染丢失率（JS Rendering Loss Rate）

#### 5.2.1 静态启发式模式（默认，无浏览器）

满足以下**全部**条件时触发 `W001 suspected-csr-shell`：

1. `Tokens(main_text) < csr_min_tokens`（默认 50）；
2. 且满足以下任一：
   * 存在**空的** SPA 挂载点：`#root`、`#app`、`#__next`、`#__nuxt`、`#___gatsby`、`#svelte`、`app-root`、`[data-reactroot]`、`[ng-version]`，且其 Cleaned 文本为空；
   * 或内联 `<script>` 字节数占原始 HTML 字节数比例 > `0.7`（`csr_script_ratio`）。外链脚本（`<script src>`）无法计入字节数，此类 SPA 主要依靠挂载点判定。

> **实现注意：** `noscript` 证据、挂载点判定均基于**原始** DOM，而非 Cleaned DOM（后者已删除 `noscript`）。

> **为什么需要"空"挂载点：** Next.js / Nuxt 的 SSR 页面同样有 `#__next` / `#__nuxt`，但其中有完整内容，不应误报。

额外检测：若页面含 `<noscript>` 且其文本包含 "enable JavaScript" / "启用 JavaScript" 等字样，作为证据附加到 `W001`。

#### 5.2.2 完整渲染模式（`--render`）

对比纯 HTTP 抓取正文 $T_{\text{raw}}$ 与渲染后正文 $T_{\text{rendered}}$ 的 Token 差异（两者走完全相同的清洗与抽取流程）：

$$\text{LossRate} = \max\left(0,\; 1 - \frac{\text{Tokens}(T_{\text{raw}})}{\max(1,\ \text{Tokens}(T_{\text{rendered}}))}\right)$$

* `LossRate > max_js_loss_rate`（默认 0.30）→ `E001 js-rendering-loss`。
* 当 `--render` 启用时，`W001` 自动被 `E001` 取代（不重复报告）。
* 证据：两个 Token 数、渲染后新增内容的前 3 个段落预览（各 ≤ 120 字符）。

**JSON-LD 依赖检测：** 对比 raw 与 rendered 中 `application/ld+json` 块的 `@type` 集合：

* 仅在 rendered 中出现的 `@type`（如 `Product`、`FAQPage`）→ `W007 jsonld-requires-js`。
* 静态模式下若 raw 中无任何 JSON-LD，**不报告**（无法区分"没有"与"JS 注入"），仅在 Metrics 中记录 `jsonld_types_raw = []`。

**渲染参数：** 先 `wait_until="load"`，再等待网络空闲最多 5s（带长轮询 / WebSocket 的页面永远不会"空闲"，不能把 `networkidle` 作为硬条件，Playwright 官方也不推荐依赖它）；总超时 30s，视口 1280×800，禁用图片/字体/媒体加载以加速，UA 使用 Playwright 默认 Chromium UA。

### 5.3 指标二：信噪比与事实密度（SNR & Fact Density）

#### 5.3.1 信噪比（SNR）

$$\text{SNR} = \frac{\text{Tokens}(T_{\text{main}})}{\max(1,\ \text{Tokens}(T_{\text{all\_visible}}))}$$

* `SNR < min_snr`（默认 0.25）→ `W002 low-snr`。
* 当 `Tokens(T_{all_visible}) < 100` 时跳过此规则（短页面上比例无统计意义），状态记为 `skipped: insufficient_content`。
* 证据：两者 Token 数；**Top 5 噪声来源**——按 Token 数排序的非正文顶层区块（如 `nav`、`footer`、`[class*=cookie]`、`aside`），附 CSS 选择器与行号，帮助开发者定位删减对象。

#### 5.3.2 事实信号密度（Fact Density）

统计正文中可被 AI 直接引用的"硬信息"：

| 类别 | 匹配示例（正则在 `rules/patterns.py` 中集中维护） |
| --- | --- |
| 百分比 | `35%`、`35.5 %`、`百分之三十` |
| 货币金额 | `$29`、`€1,200`、`¥99`、`USD 10`、`99 元`、`3 万元` |
| 日期 | `2026-11-24`、`Nov 24, 2026`、`2026年11月24日`、`Q3 2026` |
| 带单位数值 | `512 tokens`、`10 MB`、`200ms`、`3x`、`5 倍` |
| 一般数字 | 长度 ≥ 2 的独立数字（排除年份已被日期规则捕获的部分） |

$$\text{FactDensity} = \frac{\text{匹配数}}{\text{Tokens}(T_{\text{main}})} \times 100 \quad (\text{单位：每百 Token})$$

* `FactDensity < min_fact_density`（默认 0.5）且 `Tokens(T_{main}) ≥ 200` → `I002 low-fact-density`（Info）。
* 该指标是**辅助参考**，叙事型博客天然较低，因此仅为 Info 级别，默认不影响退出码。

### 5.4 指标三：Markdown 信息保真度（Markdown Conversion Fidelity）

#### 5.4.1 表格留存率

**分母（期望表格集合）：**

* 所有**数据表格** `<table>`：排除 `role="presentation"` / `role="none"`、行数 < 2、或列数 < 2 的布局表格；嵌套表格只计最外层。
* 所有**ARIA 伪表格**：`[role="table"]`、`[role="grid"]` 且非 `<table>` 元素（典型的 `div + CSS Grid` 方案）。

**分子（成功转换的表格）：** 对每个期望表格**单独**执行 `markdownify`，若输出包含合法 GFM 分隔行（正则 `^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$`；GFM 规范只要求至少 1 个 `-`）且列数与源表格首行列数一致，则计为成功。

> 逐表转换（而非全页转换后计数）使每个失败表格都能被**精确定位到源码行号**。

$$\text{TableRetention} = \frac{\text{成功表格数}}{\text{期望表格数}}$$

* 期望表格数为 0 → 跳过。
* `TableRetention < min_table_retention`（默认 0.85）→ `W003 md-table-collapsed`。
* 每个失败表格附带**失败原因**（可多选）：`aria-pseudo-table`、`nested-table`、`colspan-rowspan`、`no-header-row`、`block-content-in-cell`（单元格内含列表 / 段落 / 换行）、`column-mismatch`。

#### 5.4.2 标题层级连续性

基于 Cleaned DOM 中**可见**的 `h1`–`h6`（同时识别 `[role="heading"][aria-level]`）：

| 子检查 | 默认 | 说明 |
| --- | --- | --- |
| `missing-h1` | 启用 | 无任何 H1 |
| `level-skip` | 启用 | 相邻标题向下跳级 > 1（如 H2 → H4）；向上跳级（H4 → H2）合法 |
| `first-heading-not-h1` | 关闭 | 第一个标题不是 H1（导航 / 页眉中常有 H2，默认开启误报较多） |
| `multiple-h1` | 关闭 | 多个 H1（HTML5 下合法，可通过 `allow_multiple_h1 = false` 开启） |
| `empty-heading` | 启用 | 标题文本为空（常见于仅含图标的标题） |

任一子检查命中 → `W004 heading-hierarchy-skip`，每个问题独立一条 Diagnostic，附行号与相邻标题文本。

### 5.5 指标四：RAG 切片完整度（RAG Chunking Integrity）

模拟 `chunk_size`（默认 512）tokens、`chunk_overlap`（默认 50）tokens 的切片器，遍历所有切片 $C = \{c_1, \dots, c_n\}$。

#### 5.5.1 结构截断（Split）

满足任一即判定 $c_i$ 为结构截断切片：

* **代码块截断：** 行首围栏（≥3 个 `` ` `` 或 `~`）出现奇数次；
* **表格截断：** 包含至少一行表格数据行（`^\s*\|.*\|\s*$`），但不包含表头分隔行；
* **列表截断（v0.2，默认关闭）：** 有序列表编号不从 1 开始（如切片以 `7. ` 开头）。

$$R_{\text{split}} = \frac{|\{c_i : c_i \text{ 为截断切片}\}|}{n}$$

* $R_{\text{split}} > \text{max\_split\_rate}$（默认 0，即出现任何一个就告警）→ `W005 rag-broken-structure`。

#### 5.5.2 上下文孤立（Orphan）

满足**全部**条件即判定 $c_i$ 为孤立切片：

1. 切片内无任何 Markdown 标题行（`^#{1,6}\s`）；
2. 切片的**首个完整句子**以模糊指代词起始。

"首个完整句子"定义：若 $i = 0$ 取切片开头；否则跳过切片开头到第一个段落边界（`\n\n`）或句末标点（`.!?。！？`）为止的残句，以避免 Token 边界切出的半句造成误判。

**默认指代词表（大小写敏感，句首匹配，可配置）：**

* **英文：** `It`、`This`、`That`、`These`、`Those`、`They`、`Its`、`Their`、`Such`、`The above`、`As mentioned`、`As a result`。必须整词匹配（后接空白或标点），避免 `Items`、`Thats` 之类误命中。
* **中文：** `它`、`它们`、`该`、`这些`、`这个`、`这种`、`这里`、`上述`、`其中`、`他们`、`前者`、`后者`。中文无词边界，**不收录单字 `这`、`此`、`其`**——它们作前缀会大量误命中（`此外`、`其他`、`这款产品`）；同时维护排除表（`此外`、`其他`、`其实`、`该公司`）以降低误报。连接词（`因此`、`所以`）不算指代词，不收录。

$$R_{\text{orphan}} = \frac{|\{c_i : c_i \text{ 为孤立切片}\}|}{n}$$

* $R_{\text{orphan}} > \text{max\_orphan\_rate}$（默认 0.20）→ `W006 rag-orphan-chunk`。

#### 5.5.3 综合完整度

$$\text{Integrity} = 1 - (0.6 \cdot R_{\text{split}} + 0.4 \cdot R_{\text{orphan}})$$

* `Integrity < min_rag_integrity`（默认 0.80）→ `W008 rag-low-integrity`。
* 设计意图：`W005`/`W006` 是**细粒度**告警（适合本地调试），`W008` 是**聚合门禁**（适合 CI）。嫌噪声大的团队可 `ignore = ["W005", "W006"]` 只保留 `W008`。
* 切片数 $n < 2$ 时整个 5.5 节跳过（页面太短，不存在切片问题）。

**证据：** 每个问题切片的 `index`、`token_start..token_end`、首 80 字符预览、命中的原因。完整切片可通过 `--dump-chunks` 查看。

### 5.6 规则总表

| Rule ID | 名称 | 默认级别 | 触发条件（`rag-512` Profile） | 依赖能力 | 状态 |
| --- | --- | --- | --- | --- | --- |
| `E001` | `js-rendering-loss` | Error | `LossRate > 0.30` | `--render` | v0.2 |
| `E002` | `robots-block-search` | Error | 任一搜索类爬虫被封禁 | URL / `--site-url` | v0.1 |
| `E003` | `fetch-blocked` | Error | 抓取命中 WAF / 挑战页 / 非 2xx | URL | v0.1 |
| `W000` | `input-truncated` | Warning | 响应体超过 `max_body_bytes` | URL | v0.1 |
| `W001` | `suspected-csr-shell` | Warning | 正文 < 50 tokens 且存在空 SPA 挂载点 / 脚本占比过高 | — | v0.1 |
| `W002` | `low-snr` | Warning | `SNR < 0.25` | — | v0.1 |
| `W003` | `md-table-collapsed` | Warning | `TableRetention < 0.85` | — | v0.1 |
| `W004` | `heading-hierarchy-skip` | Warning | 无 H1 / 跳级 / 空标题 | — | v0.1 |
| `W005` | `rag-broken-structure` | Warning | `R_split > 0` | — | v0.1 |
| `W006` | `rag-orphan-chunk` | Warning | `R_orphan > 0.20` | — | v0.1 |
| `W007` | `jsonld-requires-js` | Warning | JSON-LD 类型仅在渲染后出现 | `--render` | v0.2 |
| `W008` | `rag-low-integrity` | Warning | `Integrity < 0.80` | — | v0.1 |
| `I001` | `missing-llms-txt` | Info | 无有效 `llms.txt` | URL / `--site-url` | v0.1 |
| `I002` | `low-fact-density` | Info | `FactDensity < 0.5 / 100 tokens` | — | v0.1 |
| `I003` | `robots-block-training` | Info | 训练类爬虫被封禁 | URL / `--site-url` | v0.1 |

> 相对 v0.1-draft 的新增：`E003`、`W000`、`W007`、`W008`、`I002`、`I003`。新增原因见各节说明。

### 5.7 退出码约定

| 退出码 | 含义 |
| --- | --- |
| `0` | 通过：不存在级别 ≥ `--fail-on` 的 Diagnostic |
| `1` | 失败：存在级别 ≥ `--fail-on` 的 Diagnostic |
| `2` | 运行时异常：参数 / 配置错误、网络超时、文件不存在、依赖缺失（如 `--render` 未安装 Playwright） |

* `--fail-on` 取值：`error`（默认）、`warning`、`info`、`never`。
* `strict` Profile 等价于将所有 Warning 升级为 Error（因此在默认 `--fail-on error` 下 Warning 也会导致退出码 `1`）。
* 多 Target 时：任一 Target 出现运行时异常 → 退出码 `2`（优先级最高）；否则任一 Target 失败 → `1`。

### 5.8 行内抑制（Inline Suppression，v0.2）

允许在 HTML 中局部关闭规则，语义与 eslint 一致：

```html
<!-- geolint-disable-next-line W003 -->
<div role="grid" class="pricing-matrix">...</div>

<!-- geolint-disable W004 -->
...
<!-- geolint-enable W004 -->
```

* 仅对**有源码定位**的 Diagnostic 生效（`W003`、`W004`），页面级规则（如 `W002`）只能通过配置文件忽略。
* 被抑制的 Diagnostic 仍记录在 JSON 报告的 `suppressed` 数组中，便于审计。

---

## 6. 数据模型

所有模型位于 `geolint_ai/models.py`，基于 Pydantic v2，`model_config = ConfigDict(frozen=True)`。

### 6.1 Diagnostic

```python
class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"

class Location(BaseModel):
    line: int | None = None          # 1-based，来自 sourceline
    column: int | None = None        # 1-based
    selector: str | None = None      # 稳定的 CSS 选择器，如 "main > table:nth-of-type(2)"
    chunk_index: int | None = None   # 切片相关规则使用

class Diagnostic(BaseModel):
    rule_id: str                     # "W003"
    rule_name: str                   # "md-table-collapsed"
    severity: Severity               # 已应用覆盖 / Profile 后的最终级别
    message: str                     # 人类可读的一句话
    metric: float | None = None      # 触发时的度量值，如 0.5
    threshold: float | None = None   # 对应阈值，如 0.85
    location: Location | None = None
    evidence: dict[str, Any] = {}    # 规则特定的结构化证据
    help_url: str                    # https://<docs>/rules/W003
```

### 6.2 Report

```python
class RuleStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    DISABLED = "disabled"

class TargetReport(BaseModel):
    target: str                      # URL 或文件路径
    final_url: str | None
    fetch: FetchMeta                 # status, elapsed_ms, bytes, content_type
    metrics: Metrics                 # 见 6.3
    rule_status: dict[str, RuleStatus]
    skip_reasons: dict[str, str]     # {"E001": "requires --render"}
    diagnostics: list[Diagnostic]
    suppressed: list[Diagnostic]

class Report(BaseModel):
    schema_version: str = "1"
    tool: ToolMeta                   # name, version, encoding, 关键依赖版本
    config: ResolvedConfig           # 实际生效的完整配置（便于复现）
    targets: list[TargetReport]
    summary: Summary                 # 各级别计数、exit_code
```

### 6.3 Metrics

```python
class Metrics(BaseModel):
    tokens_main: int
    tokens_all_visible: int
    tokens_rendered: int | None
    js_loss_rate: float | None
    snr: float | None
    fact_density: float | None
    table_expected: int
    table_retained: int
    table_retention: float | None
    heading_outline: list[tuple[int, str]]   # [(1, "Pricing"), (2, "Plans"), ...]
    chunk_count: int
    rag_split_rate: float | None
    rag_orphan_rate: float | None
    rag_integrity: float | None
    jsonld_types_raw: list[str]
    jsonld_types_rendered: list[str] | None
```

### 6.4 Rule 协议

```python
class Rule(Protocol):
    id: ClassVar[str]
    name: ClassVar[str]
    default_severity: ClassVar[Severity]
    needs: ClassVar[frozenset[Capability]]   # {Capability.URL, Capability.RENDER}

    def check(self, ctx: AnalysisContext, cfg: RuleConfig) -> Iterable[Diagnostic]: ...
```

`AnalysisContext` 暴露只读、惰性计算的属性：`raw_html`、`rendered_html`、`soup`、`cleaned_soup`、`main_text`、`main_markdown`、`page_markdown`、`chunks`、`jsonld_blocks`、`preflight`、`token_count(text)`。

---

## 7. 配置与预设体系（`.geolint.toml`）

### 7.1 配置来源与优先级

从高到低：

1. CLI 参数（如 `--profile`、`--chunk-size`、`--ignore`）
2. `--config <path>` 指定的文件
3. 从当前目录向上查找的第一个 `.geolint.toml`，或 `pyproject.toml` 中的 `[tool.geolint]` 段
4. 所选 Profile 的预设值
5. 内置默认值

配置在加载时经 Pydantic 严格校验：**未知键报错**（防止拼写错误静默失效），退出码 `2`。

### 7.2 内置 Profile

| 参数 | `rag-512`（默认） | `long-context` | `strict` |
| --- | --- | --- | --- |
| `chunk_size` / `chunk_overlap` | 512 / 50 | 2048 / 200 | 512 / 50 |
| `max_js_loss_rate` | 0.30 | 0.30 | 0.10 |
| `min_snr` | 0.25 | 0.30 | 0.35 |
| `min_table_retention` | 0.85 | 0.85 | 1.00 |
| `max_split_rate` | 0 | 0 | 0 |
| `max_orphan_rate` | 0.20 | 0.30 | 0.10 |
| `min_rag_integrity` | 0.80 | 0.75 | 0.90 |
| Warning → Error 升级 | 否 | 否 | **是** |
| 侧重点 | 均衡 | 信噪比与 Markdown 保真度（长窗口下切片问题自然减少） | 核心落地页 / 文档站 CI 强卡点 |

### 7.3 完整配置示例

```toml
[geolint]
profile = "rag-512"
encoding = "o200k_base"          # tiktoken 编码：o200k_base | cl100k_base
fail_on = "error"                # error | warning | info | never

[chunking]
size = 512
overlap = 50
strategy = "fixed"               # fixed | markdown
source = "main"                  # main | body
main_fallback_ratio = 0.30       # 正文占比低于该值时自动回退到 body（设为 0 关闭）

[diff]
min_delta = 0.05                 # geo-lint diff 中只展示变化超过该值的指标

[thresholds]
max_js_loss_rate = 0.20
min_snr = 0.35
min_table_retention = 0.85
max_split_rate = 0.0
max_orphan_rate = 0.20
min_rag_integrity = 0.80
min_fact_density = 0.5
csr_min_tokens = 50

[rules]
ignore = ["I001"]                # 忽略缺失 llms.txt 的提示（ID 或名称均可）

[rules.severity]                 # 单条规则级别覆盖
W004 = "error"
"low-snr" = "info"

[rules.heading]
allow_multiple_h1 = true

[rules.orphan]
extra_pronouns = ["Hierbei"]     # 追加指代词

[preflight]
site_url = "https://example.com" # 本地模式下用于拉取 robots.txt / llms.txt
search_bots = ["OAI-SearchBot", "ChatGPT-User", "Claude-SearchBot", "Claude-User",
               "PerplexityBot", "Perplexity-User"]
search_engines = ["Googlebot", "Bingbot"]   # 设为 [] 可整组关闭
training_bots = ["GPTBot", "ClaudeBot", "Google-Extended", "Applebot-Extended",
                 "CCBot", "Meta-ExternalAgent"]

[http]
timeout = 15
user_agent = "geo-lint"          # 或预设别名：oai-searchbot | claude-searchbot | perplexitybot

# 按路径覆盖（v0.2）：文档页使用更严格的阈值
[[overrides]]
files = ["dist/docs/**/*.html"]
profile = "strict"
```

---

## 8. CLI 交互设计

### 8.1 命令签名

```text
geo-lint [OPTIONS] [TARGETS]...

TARGETS                 URL、文件路径、glob（如 'dist/**/*.html'），或 '-' 表示 stdin

输入：
  --stdin               从标准输入读取 HTML（等价于 TARGET 为 '-'）
  --site-url URL        本地 / stdin 模式下用于 Pre-flight 检查的站点根 URL
  --site-root DIR       本地文件对应站点根目录，用于把文件路径映射为 URL 路径
  --render              使用 Playwright 渲染并计算 JS 丢失率（需 geo-lint-ai[browser]）
  --user-agent TEXT     自定义 UA 或预设别名

配置：
  -p, --profile NAME    rag-512 | long-context | strict
  -c, --config PATH     指定配置文件
  --chunk-size INT      覆盖切片窗口
  --chunk-overlap INT   覆盖切片重叠
  --ignore RULES        逗号分隔，如 I001,W002
  --select RULES        只运行指定规则

输出：
  -f, --format FMT      terminal（默认）| json | sarif | github（v0.2）
  -o, --output PATH     输出到文件（默认 stdout）
  --fail-on LEVEL       error（默认）| warning | info | never
  --dump-md             输出 AI 视角 Markdown（替代报告）
  --dump-chunks         输出切片模拟结果（带分隔符与 Token 区间）
  --dump-text           输出抽取的正文纯文本
  -q, --quiet           只输出 Error
  -v, --verbose         输出指标明细与 skipped 原因
  --no-color

其他：
  --list-rules          列出所有规则及其默认级别
  --explain RULE        打印规则说明、计算公式与修复建议
  --print-schema        打印 JSON 报告的 JSON Schema
  --timing              在 JSON 报告中包含耗时字段（默认不包含，以保证确定性）
  --version

后续版本新增：--jobs N（v0.2）、--baseline / --write-baseline（v0.3）
```

**子命令：**

```text
geo-lint diff BASE.json HEAD.json [--format markdown|json] [-o PATH] [--fail-on LEVEL]
    对比两份 JSON 报告，输出新增 / 已修复 / 存量问题与指标变化；退出码只由新增问题决定（v0.2，见 10.1）

geo-lint setup [--encoding NAME]
    预先下载非内置的 tiktoken 编码到缓存目录，供离线 / CI 环境使用（v0.1）
```

> 子命令名优先于 TARGET 解析：要分析名为 `diff` 或 `setup` 的本地文件，需写成 `./diff`。

### 8.2 使用示例

```bash
# 1. 基础 URL 扫描（零 Playwright，纯 HTTP + 静态启发式）
geo-lint https://example.com/pricing

# 2. 开启无头浏览器渲染对比（需 pip install "geo-lint-ai[browser]" && playwright install chromium）
geo-lint https://example.com/pricing --render

# 3. 扫描本地构建产物（CI/CD 推荐，绕开 WAF）
geo-lint ./dist/index.html --profile strict

# 4. 批量扫描构建目录，并带上站点 URL 做 Pre-flight
geo-lint 'dist/**/*.html' --site-url https://example.com

# 5. 管道输入 + 导出 AI 视角 Markdown 透视
curl -s http://localhost:3000/docs | geo-lint --stdin --dump-md > ai_view.md

# 6. 查看切片模拟结果
geo-lint ./dist/docs/api.html --dump-chunks | less

# 7. 输出 SARIF 接入 GitHub Code Scanning
geo-lint ./dist/index.html --format sarif --output geolint.sarif

# 8. 查看规则说明
geo-lint --explain W003
```

### 8.3 终端报告示意

```text
geo-lint 0.1.0 · profile=rag-512 · encoding=o200k_base

dist/pricing.html
  W003  md-table-collapsed   表格留存率 0.50 < 0.85（2 个表格中 1 个转换失败）
        └─ L142  div.pricing-matrix[role=grid]   原因: aria-pseudo-table
  W004  heading-hierarchy-skip   标题跳级 H2 → H4
        └─ L88   <h4> "Enterprise add-ons"（上一个标题 L61 <h2> "Plans"）
  W006  rag-orphan-chunk   孤立切片占比 0.33 > 0.20（3/9）
        └─ chunk #4 [1848..2360]  "This plan includes unlimited seats and..."

  Metrics  SNR 0.41 · Tables 1/2 · Chunks 9 · Integrity 0.87 · FactDensity 2.3

✖ 3 problems (0 errors, 3 warnings, 0 info) · 1 file · 312ms
```

### 8.4 `--dump-chunks` 格式

```text
═══ chunk #0 · tokens [0..512) · flags: - ═══
# Pricing
...
═══ chunk #1 · tokens [462..974) · flags: split:table ═══
| Pro | $29 | ...
```

---

## 9. 输出格式规范

### 9.1 JSON

* 顶层结构即 6.2 中的 `Report`，带 `schema_version`，破坏性变更时递增。
* 同时发布 JSON Schema（`geo-lint --print-schema`），供下游 SaaS / 仪表盘校验。
* 键与列表按确定顺序输出：`targets` 按输入顺序；`diagnostics` 按 `(severity, rule_id, line, chunk_index)` 排序。

示例（节选）：

```json
{
  "schema_version": "1",
  "tool": { "name": "geo-lint", "version": "0.1.0", "encoding": "o200k_base" },
  "targets": [{
    "target": "dist/pricing.html",
    "metrics": { "snr": 0.41, "table_retention": 0.5, "rag_integrity": 0.87 },
    "diagnostics": [{
      "rule_id": "W003",
      "rule_name": "md-table-collapsed",
      "severity": "warning",
      "message": "表格留存率 0.50 < 0.85",
      "metric": 0.5,
      "threshold": 0.85,
      "location": { "line": 142, "selector": "div.pricing-matrix" },
      "evidence": { "reasons": ["aria-pseudo-table"] },
      "help_url": "https://geo-lint.dev/rules/W003"
    }]
  }],
  "summary": { "errors": 0, "warnings": 3, "info": 0, "exit_code": 0 }
}
```

### 9.2 SARIF 2.1.0

| SARIF 字段 | 映射 |
| --- | --- |
| `tool.driver.name / version` | `geo-lint` / 包版本 |
| `tool.driver.rules[]` | 全部启用规则：`id`、`name`、`shortDescription`、`helpUri`、`defaultConfiguration.level` |
| `results[].ruleId` | `rule_id` |
| `results[].level` | `error`→`error`，`warning`→`warning`，`info`→`note` |
| `results[].message.text` | `message` |
| `results[].locations[].physicalLocation.artifactLocation.uri` | 相对仓库根的文件路径；URL 模式下为 URL |
| `results[].locations[].physicalLocation.region.startLine` | `location.line`；无行号的页面级 / 切片级告警锚定到第 1 行 |
| `results[].partialFingerprints` | `sha256(rule_id + uri + selector)`，用于跨提交去重 |
| `results[].properties` | `metric`、`threshold`、`evidence` |

> **重要局限：** GitHub Code Scanning 只能在**仓库中存在的文件**上做行内标注。若 `dist/` 未提交（通常如此），告警会出现在 Security 标签页，但不会在 PR diff 上行内评论。因此 CI 主方案是 10.1 的基线对比模式，源码映射见 10.5。

### 9.3 其他格式

* `--format github`：GitHub Actions 工作流命令 + Job Summary，见 10.2。
* `geo-lint diff ... --format markdown|json`：两份报告的对比结果，见 10.1。

---

## 10. CI/CD 集成

### 10.0 集成方式选择

`geo-lint` 发现的问题绝大多数是**页面级回归**（"这个 PR 让 /pricing 的 SNR 变差了"），而不是"某一行代码写错了"。同时，被分析的是构建产物（`dist/`），它通常不在仓库中，GitHub 无法在 PR diff 上做行内标注。因此 CI 集成的**主方案是基线对比（diff）**，SARIF 为辅助：

| 方式 | 版本 | 适用场景 | 反馈位置 |
| --- | --- | --- | --- |
| **基线对比 `geo-lint diff`**（推荐） | v0.2 | 所有项目 | PR 评论（指标变化表）+ 退出码门禁 |
| `--format github` | v0.2 | 所有项目，零配置 | Actions 运行页的 annotations + Job Summary |
| SARIF + 路径映射 | v0.2 / v0.3 | 由 Markdown 生成的静态站点 | Code Scanning，可行内标注到源 `.md` |
| 组件来源属性 | v0.3 实验 | React 等组件化项目 | 定位到组件文件（无行号） |

### 10.1 基线对比模式（主方案，v0.2）

**流程：** CI 中分别构建 base 分支与 PR 分支，各自生成 JSON 报告，再用 `geo-lint diff` 比较：

```bash
geo-lint 'dist/**/*.html' --format json -o head.json        # PR 分支构建产物
geo-lint diff base.json head.json --format markdown -o pr-comment.md
```

**输出示例（PR 评论）：**

```text
### geo-lint：本 PR 对 AI 可读性的影响

| 页面      | 指标             | base | head | 变化 |
| --------- | ---------------- | ---- | ---- | ---- |
| /pricing  | SNR              | 0.41 | 0.22 | ▼ 新增 W002 |
| /docs/api | RAG Integrity    | 0.91 | 0.93 | ▲ |
| /blog     | Tables retained  | 2/2  | 1/2  | ▼ 新增 W003 (L142) |

新增问题 2 · 已修复 0 · 存量问题 5（未阻断）
```

**规则：**

* 页面按**路径**匹配（base 与 head 中同一 `dist/` 相对路径）；新增页面的问题全部计为"新增"，删除页面忽略。
* Diagnostic 按 `partialFingerprints`（见 9.2）匹配，区分**新增 / 已修复 / 存量**。
* 退出码只由**新增问题**决定（遵循 `--fail-on`）。这让存量项目可以直接接入而不被历史问题卡住，覆盖了原 v0.3 "基线模式"的主要需求。
* 指标变化行只展示超过 `diff_min_delta`（默认 0.05）的变化，避免噪声。

**base 报告来源（二选一）：**

1. 在同一 workflow 中 checkout base 分支并构建（简单，但构建耗时翻倍）；
2. 在主分支每次合并后把 `geolint-report.json` 上传为 artifact，PR 中直接下载最新一份（推荐，更快）。

```yaml
# .github/workflows/geo-lint.yml（diff 模式，方案 2）
name: geo-lint
on: [pull_request]

permissions:
  contents: read
  pull-requests: write
  actions: read

jobs:
  geo-lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: npm ci && npm run build
      - uses: <org>/geo-lint-action@v0
        with:
          targets: "dist/**/*.html"
          site-url: https://example.com
          mode: diff                       # 自动下载主分支最新报告作为 base
          base-artifact: geolint-report
          comment: true                    # 以单条可更新评论的形式发布到 PR
```

### 10.2 `--format github`（v0.2）

输出 GitHub Actions 工作流命令，无需额外权限：

```text
::warning file=dist/pricing.html,line=142,title=W003 md-table-collapsed::表格留存率 0.50 < 0.85
```

并在设置了 `GITHUB_STEP_SUMMARY` 时写入一份 Markdown 汇总。即使文件不在仓库中，annotations 也会显示在 Actions 运行页面上。

### 10.3 SARIF 上传 GitHub Code Scanning（v0.2，辅助）

```yaml
# .github/workflows/geo-lint-sarif.yml
name: geo-lint-sarif
on: [pull_request]

permissions:
  contents: read
  security-events: write

jobs:
  geo-lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: npm ci && npm run build
      - uses: <org>/geo-lint-action@v0
        with:
          targets: "dist/**/*.html"
          profile: strict
          site-url: https://example.com
          format: sarif
          output: geolint.sarif
      - uses: github/codeql-action/upload-sarif@v4
        if: always() && hashFiles('geolint.sarif') != ''   # 退出码 2 时可能没有产出文件
        with:
          sarif_file: geolint.sarif
          category: geo-lint
```

### 10.4 pre-commit

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/<org>/geo-lint
    rev: v0.1.0
    hooks:
      - id: geo-lint
        files: ^public/.*\.html$
```

### 10.5 构建产物到源码的映射

**静态站点生成器（v0.3）：** 由 Markdown 生成页面的站点（Hugo、Astro、Docusaurus、Jekyll），产物与源文件一一对应。通过配置把产物路径映射回源文件：

```toml
[sarif.path_map]
"dist/docs/{slug}/index.html" = "src/content/docs/{slug}.md"
```

映射后，页面级告警指向源 `.md` 文件第 1 行；标题类告警（`W004`）可进一步按标题文本在源 `.md` 中查找行号。

**组件化项目（v0.3 实验）：** 若构建插件在 HTML 元素上注入了组件来源属性（如 Sentry React 组件注解生成的 `data-sentry-source-file`，或可配置的 `source_attribute = "data-source-file"`），`W003` / `W004` 等元素级告警可定位到对应组件文件（无行号）。没有此类属性时，告警仍指向构建产物，反馈依赖 10.1 的 PR 评论。

### 10.6 本地基线文件（v0.3，可选）

不使用 CI artifact 的项目，也可把基线提交进仓库：

```bash
geo-lint 'dist/**/*.html' --write-baseline .geolint-baseline.json
geo-lint 'dist/**/*.html' --baseline .geolint-baseline.json   # 只报告新增问题
```

与 10.1 的 diff 模式共用 `partialFingerprints` 匹配逻辑。

---

## 11. 确定性保障

"同输入同输出"是本项目的核心承诺，需在工程上显式保障：

| 风险源 | 措施 |
| --- | --- |
| 依赖版本漂移（trafilatura 抽取算法变化） | `pyproject.toml` 对 `trafilatura`、`markdownify`、`tiktoken` 使用**兼容版本上限**（`>=x.y,<x.(y+1)`）；升级时必须通过全量快照测试；报告中记录依赖版本 |
| trafilatura 的参数与回退策略 | 在 `core/extractor.py` 中集中固定全部参数（`favor_precision`、`favor_recall`、`include_tables`、`deduplicate=False` 等），不暴露给用户随意组合；`deduplicate` 依赖进程内缓存，同一进程处理多页时可能导致结果依赖处理顺序，必须关闭 |
| tiktoken 编码 | 编码名写入报告。**`tiktoken` 首次使用某编码时会从网络下载 BPE 文件**，默认缓存到系统临时目录；CI runner 每次都是全新环境，因此每次运行都要重新下载（实测约 3s），且离线环境会失败，与 G1 冲突。方案（D7）：wheel 内置 `o200k_base` 的 BPE 文件（3.6MB，放在 `geolint_ai/data/tiktoken/`），来源与许可见 12.3。加载时**不修改** `TIKTOKEN_CACHE_DIR`，而是用 tiktoken 的公开 API 直接构造编码：`tiktoken.Encoding(name="o200k_base", pat_str=..., mergeable_ranks=load_tiktoken_bpe(<内置文件>), special_tokens=...)`，既不污染用户环境变量，也不走缓存下载逻辑。`cl100k_base` 不内置，按需下载，或用 `geo-lint setup --encoding cl100k_base` 预先下载 |
| 字典 / 集合遍历顺序 | 所有输出列表显式排序 |
| 浮点数 | 报告中指标保留 4 位小数（`round(x, 4)`） |
| 时间戳 / 耗时 | 终端输出中展示；JSON 默认**不输出** `elapsed_ms` 等易变字段，仅在 `--timing` 时输出 |
| 网络内容变化 | 天然不确定——这正是推荐 CI 使用本地文件模式的原因 |
| `--render` 模式 | 渲染结果受网络与时序影响，**明确声明不保证确定性**；E001 阈值留有余量 |

---

## 12. 技术栈与项目目录结构

### 12.1 依赖

| 类型 | 依赖 | 用途 |
| --- | --- | --- |
| 运行时 | Python ≥ 3.10 | |
| 核心 | `typer` | CLI |
| 核心 | `rich` | 终端渲染 |
| 核心 | `pydantic` ≥ 2 | 数据模型与配置校验 |
| 核心 | `httpx` | HTTP 客户端 |
| 核心 | `trafilatura` ≥ 2.0 | 正文抽取（含 Markdown 输出） |
| 核心 | `beautifulsoup4` | DOM 解析与定位 |
| 核心 | `markdownify` | HTML → Markdown |
| 核心 | `tiktoken` | Token 计数 |
| 核心 | `protego` | robots.txt 解析（支持通配符，比标准库 `urllib.robotparser` 更贴近 Google 规范） |
| 核心 | `tomli`（仅 Python 3.10） | TOML 读取，3.11+ 使用标准库 `tomllib` |
| 可选 `[browser]` | `playwright` | `--render` |
| 开发 | `pytest`、`syrupy`（快照）、`hypothesis`、`ruff`、`mypy` | |

### 12.2 目录结构

```text
geo-lint/
├── pyproject.toml              # 分发名 geo-lint-ai；entry point: geo-lint = geolint_ai.cli:app
├── README.md                   # 项目说明、快速上手与标杆案例
├── .geolint.toml               # 默认配置示例
├── docs/
│   ├── rfc-0001-geo-lint.md    # 本文档
│   └── rules/                  # 每条规则一页：原理、示例、修复建议（--explain 的数据源）
│       ├── E001.md
│       └── ...
├── scripts/
│   └── build_encoding.py       # 从固定版本的 gpt-oss tokenizer.json 生成 o200k_base.tiktoken 并校验 SHA-256
├── src/
│   └── geolint_ai/
│       ├── __init__.py
│       ├── __main__.py         # python -m geolint_ai
│       ├── cli.py              # Typer 命令行入口
│       ├── config.py           # Profile 与 TOML 配置加载、合并、校验
│       ├── profiles.py         # 内置 Profile 定义
│       ├── models.py           # Pydantic 数据模型（Diagnostic, Report, Metrics）
│       ├── errors.py           # 运行时异常类型（映射到退出码 2）
│       ├── diff.py             # geo-lint diff：报告对比、指纹匹配（v0.2）
│       ├── data/
│       │   └── tiktoken/
│       │       ├── o200k_base.tiktoken   # 由 gpt-oss tokenizer.json 转换生成（见 12.3）
│       │       ├── LICENSE-gpt-oss       # Apache-2.0 全文
│       │       └── NOTICE                # 来源、固定版本、所做修改
│       ├── fetchers/
│       │   ├── base.py         # FetchResult / Fetcher 协议
│       │   ├── http.py         # httpx 抓取、WAF 识别
│       │   ├── preflight.py    # robots.txt / llms.txt 获取（按 origin 缓存）
│       │   ├── local.py        # 本地文件、glob 与 Stdin 读取
│       │   └── browser.py      # 可选 Playwright 渲染封装（延迟 import）
│       ├── core/
│       │   ├── context.py      # AnalysisContext（惰性派生数据）
│       │   ├── dom.py          # DOM 清洗、可见性判断、选择器生成
│       │   ├── extractor.py    # 正文抽取与 Markdown 转换
│       │   ├── tokens.py       # tiktoken 封装；用内置文件直接构造 Encoding，不依赖下载缓存
│       │   ├── chunker.py      # 切片模拟器（fixed / markdown）
│       │   ├── suppress.py     # 行内抑制注释解析（v0.2）
│       │   └── engine.py       # 规则调度、级别覆盖、报告汇总
│       ├── rules/
│       │   ├── base.py         # Rule 协议、注册表、Capability
│       │   ├── patterns.py     # 共享正则（指代词、事实信号、Markdown 结构）
│       │   ├── preflight.py    # E002 / I001 / I003
│       │   ├── fetch.py        # E003 / W000
│       │   ├── js_loss.py      # E001 / W001 / W007
│       │   ├── snr.py          # W002 / I002
│       │   ├── markdown.py     # W003 / W004
│       │   └── rag_chunks.py   # W005 / W006 / W008
│       └── reporters/
│           ├── base.py
│           ├── terminal.py     # Rich 终端报告
│           ├── dump.py         # --dump-md / --dump-chunks / --dump-text
│           ├── json_rep.py     # JSON 序列化输出
│           ├── github.py       # GitHub 工作流命令 + Job Summary（v0.2）
│           ├── diff_md.py      # diff 结果的 Markdown PR 评论（v0.2）
│           └── sarif.py        # SARIF 2.1.0 输出
└── tests/
    ├── fixtures/
    │   ├── csr_shell_react.html
    │   ├── ssr_nextjs.html          # 有 #__next 但内容完整（W001 反例）
    │   ├── div_grid_table.html
    │   ├── nested_table.html
    │   ├── heading_skip.html
    │   ├── high_noise.html
    │   ├── long_doc_with_code.html
    │   ├── robots/                  # 各种 robots.txt 样本
    │   └── llms/                    # 有效 / 无效 llms.txt 样本
    ├── snapshots/                   # syrupy 生成的 JSON 报告快照
    ├── test_rules_*.py              # 每个规则文件一组单元测试
    ├── test_chunker.py
    ├── test_config.py
    ├── test_reporters.py            # SARIF 用官方 schema 校验
    ├── test_cli.py                  # 退出码、参数组合
    ├── test_determinism.py          # 同输入多次运行输出字节一致
    └── test_encoding.py             # 内置编码与官方 o200k_base 一致性（见 12.3）
```

### 12.3 内置编码文件的来源与许可（决策 D7）

**问题：** tiktoken 的代码是 MIT 许可，但 `o200k_base.tiktoken` 数据文件由 OpenAI 在 `openaipublic.blob.core.windows.net` 上托管，**没有附带任何许可声明**，直接再分发的授权状态不明确。

**方案：从有明确开源许可的来源生成该文件。** OpenAI 发布的 `openai/gpt-oss-20b`（Hugging Face）以 **Apache-2.0** 许可提供 `tokenizer.json`。2026-12-01 实测：

| 校验项 | 结果 |
| --- | --- |
| gpt-oss `tokenizer.json` 普通词表与 `o200k_base` 的 (字节序列, rank) 对 | **199,998 / 199,998 完全一致**，无多余或缺失 |
| 转换生成的 `.tiktoken` 文件 SHA-256 | `446a9538…fb1a2d`，与官方文件**字节级一致**，也等于 tiktoken 源码中硬编码的 `expected_hash` |
| 用生成文件构造的 Encoding 与 `tiktoken.get_encoding("o200k_base")` 的编码结果 | 24 组样本（中英文、emoji、代码、表格、随机 Unicode）**全部一致** |

gpt-oss 的特殊 token（harmony 格式）不使用；`o200k_base` 的两个特殊 token（`<|endoftext|>`、`<|endofprompt|>`）及切分正则 `pat_str` 取自 tiktoken 源码（MIT）。

**落地步骤：**

1. `scripts/build_encoding.py`：下载**固定版本**的 gpt-oss `tokenizer.json`（`revision=6cee5e81ee83917806bbde320786a8fb61efebee`），按 GPT-2 byte↔unicode 映射还原字节序列，按 rank 排序写成 `base64 rank` 行格式，**断言** SHA-256 等于 `446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d`，不一致则失败。
2. 生成文件提交到仓库；CI 中重跑脚本并比对，防止文件被意外改动。
3. 随文件附带 Apache-2.0 全文（`LICENSE-gpt-oss`）与 `NOTICE`，`NOTICE` 中写明：来源仓库与 revision、原始许可、所做修改（"由 tokenizer.json 格式转换为 tiktoken BPE 格式，仅保留普通词表"）。这满足 Apache-2.0 第 4 条（附许可副本、注明修改）的要求。gpt-oss 仓库无 `NOTICE` 文件，其 `USAGE_POLICY` 仅要求遵守适用法律。
4. 在项目 README 的 Third-party notices 一节中列出该文件。
5. `tests/test_encoding.py`：离线测试校验内置文件 SHA-256；标记为 `network` 的测试在可联网时与 `tiktoken.get_encoding("o200k_base")` 对比一组固定样本的编码结果。

**佐证：** 广泛使用的 `litellm`（MIT）在其 wheel 中直接内置了 OpenAI 原始的 `o200k_base` / `cl100k_base` 文件（2026-12-01 检查 v1.112.0）。这说明社区普遍这样做，但**不等于获得授权**，因此本方案仍以 Apache-2.0 来源为准。

**`cl100k_base`：** 没有找到同等的开源许可来源，**不内置**，维持按需下载 / `geo-lint setup` 方案。

> 以上是工程层面的来源梳理，不构成法律意见；若项目归属公司，发布前建议请法务确认。

---

## 13. 测试策略

| 层级 | 方式 | 覆盖要求 |
| --- | --- | --- |
| 规则单元测试 | 每条规则至少 1 个**正例**（应触发）+ 1 个**反例**（不应触发）+ 1 个**边界例**（恰好等于阈值） | 100% 规则覆盖 |
| 快照测试 | 对 `tests/fixtures/` 下每个 HTML 生成 JSON 报告快照；依赖升级时 diff 必须人工审阅 | 全部 fixture |
| 属性测试 | `hypothesis` 生成随机 Markdown，验证切片器不变量：切片覆盖全部 Token、相邻切片重叠恰为 `overlap`、`R_split / R_orphan ∈ [0,1]` | chunker、公式 |
| 确定性测试 | 同一 fixture 连续运行 5 次，JSON 输出字节一致 | 全部 fixture |
| SARIF 校验 | 用 SARIF 2.1.0 官方 JSON Schema 校验输出 | reporters |
| CLI 测试 | `typer.testing.CliRunner` 覆盖退出码 0/1/2 与主要参数组合 | cli |
| 网络测试 | `respx` mock `httpx`；不在 CI 中访问真实网络 | fetchers |
| 浏览器测试 | 标记 `@pytest.mark.browser`，仅在单独 job 中运行 | browser |
| 真实站点回归（非门禁） | 每周定时任务扫描 Benchmark 站点列表，记录指标变化，用于发现误报 | v0.3 |

**误报预算：** 在 Benchmark 集合上，任一 Warning 规则人工确认的误报率需 < 10% 才能进入默认启用状态；否则默认关闭并标记 `experimental`。

---

## 14. 性能与资源预算

| 场景 | 目标 | 说明 |
| --- | --- | --- |
| 冷启动（`geo-lint --version`） | < 300ms | 重依赖（trafilatura、tiktoken、playwright）延迟 import |
| 本地单页（≤ 500KB HTML） | P95 < 1s | 含 tiktoken 编码加载；CI 中加入性能测试，超时即失败 |

**tiktoken 加载实测**（2026-11-24，macOS，Python 3.14）：

| 场景 | 耗时 |
| --- | --- |
| `o200k_base` 首次使用（含下载） | 2.93s |
| `o200k_base` 已缓存 | 0.098s |
| `cl100k_base` 首次使用（含下载） | 1.41s |

结论：只要编码文件在本地（D7 内置方案），编码加载约 0.1s，1s 目标可行；瓶颈在下载而非加载。
| 本地批量 100 页 | < 30s | v0.2 支持 `--jobs N` 多进程 |
| URL 单页 | 网络时延 + < 1s | |
| `--render` 单页 | < 15s | 受目标站点影响 |
| 内存 | < 300MB / 进程 | 10MiB 上限的 HTML 输入 |

---

## 15. 风险、局限与已知取舍

| 风险 / 局限 | 影响 | 缓解 |
| --- | --- | --- |
| 真实 AI 爬虫的行为不透明（是否执行 JS、如何抽取正文因厂商而异） | 指标只能近似真实链路 | 文档明确"模拟最朴素链路"的定位；Profile 可调 |
| trafilatura 在非文章类页面（定价页、落地页）上可能抽取不全 | SNR 偏低导致误报 | 提供 `--dump-text` 让用户核验；支持 `main_selector = "main"` 配置手动指定正文区域（v0.2） |
| 静态模式无法识别 CSS 隐藏元素 | SNR 分母偏大 | 文档说明；`--render` 下精确处理 |
| 指代词启发式对多语言覆盖有限 | `W006` 漏报 / 误报 | 词表可配置；v0.x 只承诺中英文 |
| `robots.txt` 中的爬虫名称会随厂商更新 | 列表过时 | 列表可配置，随版本更新并在 CHANGELOG 中说明 |
| 用户可能将"全部通过"理解为"会被 AI 引用" | 预期管理 | README 与终端输出中明确非目标 |
| SARIF 在未提交的构建产物上无法行内标注 | CI 体验打折 | CI 主方案改为 diff 模式 PR 评论（10.1），源码映射见 10.5 |
| 包名 `geo-lint` 在 PyPI 上不可注册 | 无法以预期名称发布 | 采用 `geo-lint-ai`（D1），CLI 命令名不变 |
| tiktoken 编码文件需联网下载 | 离线 / CI 环境失败或变慢 | 随包内置（D7） |

---

## 16. 演进路线图（Roadmap）

### v0.1 — MVP（第 1–2 周）

**范围：**
* 纯 HTTP、本地文件、glob、Stdin 输入
* Pre-flight（`E002`、`I001`、`I003`）、抓取检测（`E003`、`W000`）
* 静态启发式 CSR 检测（`W001`）
* 四大指标中的静态部分：`W002`、`I002`、`W003`、`W004`、`W005`、`W006`、`W008`
* Rich 终端报告、`--dump-md` / `--dump-chunks` / `--dump-text`、JSON 输出
* 内置 Profile（CLI 参数选择）
* 内置 `o200k_base` 编码文件、`geo-lint setup` 子命令、切片来源自动回退

**验收标准：**
* 全部 fixture 规则测试与确定性测试通过
* 对 5 个手工挑选的真实站点人工复核，无明显误报
* 断网环境下本地文件模式可完整运行；本地单页 P95 < 1s 的性能测试通过
* 已在 PyPI 注册 `geo-lint-ai`
* `pip install geo-lint-ai` 后 `geo-lint --help` 可用，未安装 Playwright 时 `--render` 给出清晰安装提示并以 `2` 退出

### v0.2 — CI/CD 就绪（第 3 周）

**范围：**
* 可选 Playwright `--render`（`E001`、`W007`），渲染模式下精确可见性过滤
* `.geolint.toml` / `pyproject.toml` 配置、规则级别覆盖、路径级 overrides
* **`geo-lint diff` 基线对比模式**与 PR 评论（CI 主方案）、`--format github`
* SARIF 输出、官方 GitHub Action（支持 diff 模式）、pre-commit hook
* 行内抑制注释、`--jobs` 并行、`main_selector` 配置

**验收标准：**
* 在示例仓库中故意引入 CSR 回归，Action 在 PR 中发布指标对比评论，并以退出码 `1` 阻断 PR
* 示例仓库存在存量问题时，不引入新问题的 PR 能通过
* SARIF 通过官方 Schema 校验并成功上传至示例仓库的 Code Scanning

### v0.3 — 社区冷启动（第 4 周）

**范围：**
* 用 `geo-lint` 批量审计 10–20 个知名 SaaS 官网（定价页 + 文档首页），产出公开 Benchmark Case Study
* 本地基线文件、静态站点生成器路径映射（`[sarif.path_map]`）、组件来源属性定位（实验）
* 第三方规则 `entry_points` 插件接口
* 发布至 GitHub 与技术社区收集真实 Issue

**验收标准：**
* Benchmark 报告包含每个站点的完整指标、原始 JSON 与复现命令
* 依据 Benchmark 人工复核结果，调整误报率 > 10% 的规则默认阈值或状态

### 后续候选（未排期）

* `X-Robots-Tag` / `<meta name="robots">` 中 `noai`、`noindex` 等指令检测
* Sitemap 驱动的站点级扫描
* 语义切片策略（按句子 / 段落）模拟
* JSON-LD 结构校验（必填字段，基于 schema.org）
* VS Code 扩展（基于 JSON 输出）

---

## 17. 设计决策记录（原"待决问题"）

| # | 问题 | 决策 | 依据 |
| --- | --- | --- | --- |
| D1 | PyPI 包名 | PyPI 分发名 **`geo-lint-ai`**；Python import 名 **`geolint_ai`**；CLI 命令名仍为 **`geo-lint`** | `geolint` 已被一个地理空间数据校验工具占用（2026-11-24 查询，v0.2.1）。PyPI 会拒绝去掉 `-`/`_`/`.` 后与已有项目同名的注册，因此 `geo-lint` 几乎必然注册失败；且同时安装时 import 名 `geolint` 会冲突。`geo-lint-ai` 当时未被占用。CLI 命令名不受 PyPI 约束 |
| D2 | 默认 Token 编码 | **`o200k_base`**，可配置 `cl100k_base` | 覆盖当前主流模型。实测同一段中文 o200k 计 2000 tokens、cl100k 计 2500 tokens（多约 25%）。大多数阈值是比例，不受影响；受影响的只有绝对值参数（`csr_min_tokens`、`chunk_size`），文档中统一注明"以 o200k token 计" |
| D3 | 切片来源默认值 | 默认 **`main`**，带自动回退（见 4.3） | 贴近主流 RAG 摄取方案；回退机制兜住 trafilatura 在落地页上抽取不全的情况 |
| D4 | `Googlebot` / `Bingbot` 是否纳入 `E002` | **纳入**，但单独成组 `search_engines`，告警消息不同 | 它们直接影响 AI Overviews、Copilot 等 AI 搜索结果；单独成组可在消息中说明影响面，且可整组关闭 |
| D5 | `W008` 与 `W005`/`W006` 的冗余 | **全部默认启用**，不改动 | `W008` 是 CI 聚合门禁，`W005`/`W006` 提供定位明细；若 Benchmark 显示噪声过大，再考虑在 `strict` 中关闭明细规则 |
| D6 | 事实密度是否引入 `dateparser` | **不引入**；正则集中在 `rules/patterns.py`，每种格式配测试用例 | 保持轻量；该指标仅为 Info 级辅助信号，可接受近似 |
| D7 | tiktoken 编码文件的离线可用性 | **随包内置 `o200k_base`**（由 Apache-2.0 的 gpt-oss tokenizer 生成）；`cl100k_base` 按需下载 / `geo-lint setup` | 见 11、12.3、14 节 |
| D8 | 构建产物无法在 PR 中行内标注 | 主方案改为**基线对比（diff）模式**；SARIF 降为辅助 | 绝大多数问题是页面级回归，"哪个页面变差了"比行号更有用；只按新增问题阻断，存量项目也能直接接入。见 10.0、10.1 |

**仍需确认：**

1. ~~tiktoken BPE 文件随包再分发的许可~~ → 已解决（2026-12-01）：改为从 Apache-2.0 的 gpt-oss `tokenizer.json` 生成，结果与官方文件字节级一致，见 12.3。
2. 发布前需在 PyPI 实际注册 `geo-lint-ai` 占位，以确认 D1 可行。

---

## 18. 附录

### 18.1 规则修复建议速查

| Rule ID | 常见根因 | 修复建议 |
| --- | --- | --- |
| `E001` / `W001` | 纯 CSR 的 SPA | 改用 SSR / SSG / 预渲染（Next.js、Nuxt、Astro、`prerender.io`）；至少保证核心正文与 JSON-LD 出现在首屏 HTML 中 |
| `E002` | `robots.txt` 中 `User-agent: *` + `Disallow: /` 或误封特定 bot | 为搜索类 AI 爬虫添加显式 `Allow` 组 |
| `E003` | WAF / Bot 防护拦截 | 在 WAF 中为已验证的 AI 搜索爬虫放行（按官方公布的 IP 段或签名验证） |
| `W002` | 导航 / 页脚 / 弹窗文本过多 | 使用 `<main>`、`<article>` 语义标签包裹正文；将 Cookie 弹窗等延迟到交互后注入 |
| `W003` | `div` 伪表格、合并单元格 | 对表格数据使用原生 `<table>` + `<thead>`；避免 `colspan/rowspan`；单元格内避免块级元素 |
| `W004` | 为视觉样式选择标题级别 | 标题级别表达大纲结构，视觉大小交给 CSS |
| `W005` | 超长表格 / 代码块 | 拆分为多个带标题的小表格 / 代码块 |
| `W006` | 段落以指代词开头、标题间隔过长 | 增加小标题密度；关键段落首句点明主语 |
| `W007` | JSON-LD 由 GTM / 客户端脚本注入 | 在服务端渲染 JSON-LD |
| `I001` | 未提供 `llms.txt` | 按 llmstxt.org 约定在站点根目录提供 Markdown 导航 |

### 18.2 变更记录

| 版本 | 日期 | 变更 |
| --- | --- | --- |
| Rev.1（原 v0.1-draft） | — | 初稿：三层架构、四大指标、9 条规则、Profile、CLI、路线图 |
| Rev.2 | 2026-11-24 | 细化：术语表；流水线与 DOM 清洗规则；切片算法；每个指标的精确判定、边界条件与证据格式；搜索类 / 训练类爬虫分级；新增 `E003`/`W000`/`W007`/`W008`/`I002`/`I003`；数据模型与 Rule 协议；配置优先级与完整 Profile 参数表；`--fail-on`；JSON/SARIF 字段映射；CI 集成；确定性保障；测试策略；性能预算；风险与待决问题；修复建议速查 |
| Rev.3 | 2026-11-28 | 待决问题转为决策记录（D1–D8）：包名改为 `geo-lint-ai` / `geolint_ai`；默认编码 `o200k_base` 并随包内置，新增 `geo-lint setup`；切片来源自动回退；`Googlebot`/`Bingbot` 单独成组；CI 主方案改为 `geo-lint diff` 基线对比 + PR 评论，新增 `--format github`；SARIF 路径映射与组件来源定位；补充 tiktoken 加载实测数据 |
| Rev.4 | 2026-12-01 | 解决编码文件许可问题：新增 12.3，`o200k_base` 改由 Apache-2.0 的 gpt-oss `tokenizer.json` 生成（已验证字节级一致）；加载方式改为直接构造 `tiktoken.Encoding`，不再修改 `TIKTOKEN_CACHE_DIR` |
