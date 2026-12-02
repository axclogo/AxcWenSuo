# 变更日志

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 与
[语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [0.3.0] - 2026-12-02

### Added
- 调用方集成说明：多来源排名/状态、模型引用、阈值契约、空授权集合、后续阅读授权及资源所有权。
- `KnowledgeBase.rebuild(root)` 全量重建 API：旧版本索引可直接处理，持锁清理派生存储并严格同步，无需手动删除目录。
- SDK 严格同步/搜索：`sync(strict=True)`、`SearchOptions(strict=True)`、结构化 `SyncError`。
- 持久化同步完成状态、`sync_status()`、结果完整性状态与同步报告问题详情；与 stale 分离。
- 请求级 candidates、可选检索诊断、record_gaps 开关、按过滤范围检查缺失标识符。
- doc_ids 精确集合过滤和 tags_any 任意标签过滤；来源 doc_sha256 与 read 期望版本检查。
- `.py/.js/.ts/.json/.yaml/.yml/.toml/.rst` 纯文本支持及显式 include 的不支持格式报告。
- 调用方异步封装示例，覆盖排队、取消、后台失败及关闭收尾；SDK 公开契约与回归测试。

### Fixed
- Markdown 头部 YAML 损坏或字段类型非法改为解析失败，不再退回正文；显式缺失配置文件报错。
- Docling 使用当前类型契约和真实 Excel 来源坐标，修复偏移表格行号；转换器由实例持有并随 close 释放。
- 解析器版本变化重新处理已有文档；损坏索引 JSON、缓存缺字段、召回段缺失不再补默认值或跳过。
- 模型拒绝猜测特殊记号与向量输出名，重排校准参数必须有限、temperature 为正，logits 形状明确校验。
- 非法请求在同步前校验，避免先发生索引写入或被模型缺失错误遮盖。
- 解析失败缓存关联实际尝试解析的字节，文件在解析期间更新后不会误缓存新内容的失败。
- 同步按模型内容身份失效已加载编码器，即使大小/mtime 未变也会正确重载。
- 删除失败补充文件上下文，已知 ONNX 原生异常转换为领域运行错误并保留原因。
- 异步调用方示例及时释放取消后完成的成功结果，关闭时汇总后台与关闭错误。
- 多文件类型过滤改为 OR，避免多个后缀互相排斥。
- 搜索使用单一 WAL 读快照，避免并发写入造成召回和结果组装跨版本。
- 跨位置类型/工作表扩展使用 section 位置，避免生成错误的精确范围。
- tokenizer.json 单独变化时重新加载向量编码器，保持模型身份与资源一致。
- 重排配置缺少阈值时即使候选为空也明确报错。

### Changed
- CI 使用支持 Node.js 24 的 checkout/setup-uv 维护版本，macOS 使用显式 Intel 运行器。
- 文档统一为通用使用指南、接口契约和开发规范；移除一次性对接材料与私有评测记录，示例使用中性技术内容。
- 移除 entry=eval 的搜索兼容分支；record_gaps 统一控制缺口写入，entry 只接受 api/cli；基准脚本同步迁移。
- 明确拒绝跨线程、重入、进行中关闭及关闭后操作；保留 SQLite 线程检查。
- 无同步搜索在未建立索引、向量缺失或模型身份不符时失败，不返回不完整的普通成功结果。
- JSON schema 1 新增字段；SQLite 索引协议升为 4，同步标记为必需数据，旧索引直接拒绝并要求重建。
- 移除旧索引 unknown 兼容路径、未发布模型占位、未使用的词频方法和重复工具；不提供旧版适配层。
- Markdown 解析器版本为 2，Docling 适配层版本为 3，切段版本为 3；来源哈希为结果必需字段。
- read 元信息来自当前读取文件；文档哈希取实际解析的源字节，Docling 转换期间变更明确失败。

## [0.2.1] - 2026-12-02

### Changed
- 查询疑问词表补上口语问法（是啥、啥意思、什么意思、有没有、在哪、是不是），按从长到短替换（FR-504）。

### Added
- `Filters` 从包顶层导出（`from axc_wensuo import Filters`）。
- 新增 `docs/USAGE.md` 使用指南；README 改为介绍痛点、效果与原理，命令行、配置、API 等细节移到使用指南。

## [0.2.0] - 2026-12-01

按 `docs/REQUIREMENTS.md` v1.1。首次发布到 PyPI。

### Changed
- 切段版本 2（FR-401~406）：空标题单元并入首个子章节；表格前的短说明作为表格标题随表头重复；表格段参与短段合并；
  不跨工作表合并。减少仅含标题的短段。
- 检索默认参数：BM25 `b=0.5`、RRF 常数 20、`w_dense=0.25`，新增关键词头名加分（FR-602，借鉴 qmd）。
- 关键词召回前去掉查询里的疑问词（FR-504），避免索引类文档靠“怎么”“哪些”排到第一。
- `show` JSON 去掉 `rank`，增加 `schema_version`、`score`、`sources`；结果元素增加 `expanded`。
- `path_prefix` 区分大小写；`missing_identifiers` 按第 4 节子串加边界判断。

### Added
- 发布默认向量模型 Release `models-v1`，`ws models download` 可用；哈希写入 `embedder_meta.py`。
- 重排模型的 `model_meta.json` 可以不带 `default_min_score`，阈值改由 `rerank.min_score` 或 `min_score` 提供（FR-611）。
- CI：失败用例写成注解；新增 docs 扩展（Docling）测试任务。
- `--expand-section` / `SearchOptions(expand_section=True)`：结果扩展为命中段所在章节（FR-605，借鉴 haiku.rag）。
- `tools/export_embedder.py` 导出后校验 opset、单文件、可加载、输出名与形状。

### Removed
- MCP 服务（`ws mcp`、`mcp` 扩展）；需要的调用方基于 Python API 自行封装。
- 未使用的 `open_knowledge_base`。

### Fixed
- Windows 下命令行输出中文时按代码页编码崩溃（`UnicodeEncodeError`）；标准输出和错误输出固定为 UTF-8。
- 开启向量时任何过滤条件都报 `no such column: c.scope`。
- 坏符号链接、无读权限文件、超长 CSV 单元格导致整次同步失败；现在记为跳过或解析失败，其余文件照常同步。
- 修改 `scope_rules` 后专题不更新；删除或排除的文件失败记录残留；解析失败文件每次重算哈希。
- DOCX 标题级别被抬高；`## C#` 标题被截成 `C`；单列管道表格不识别；多行 CSV 记录起始行号错误；
  配置接受 NaN/Infinity；`ws gaps --limit` 不校验；Docling 缓存残留；向量末窗口重复计数。

## [0.1.0] - 2026-11-26

首个 Alpha 版本。

### Added

- 知识库门面 `KnowledgeBase`：打开/关闭、增量同步、检索、阅读、`show`、文档/专题列表、诊断、缺口、评测。
- 目录扫描与收纳规则：扩展名、include/exclude glob、大小上限、隐藏文件、索引目录、符号链接。
- 专题规则四级优先：文件头 YAML > `scope_rules` > 第一级子目录 > `_root`。
- 解析器：Markdown（标题/段落/列表/代码块/管道表格/文件头 YAML）、TXT（UTF-8 与 GB18030）、CSV/TSV；
  PDF/DOCX/PPTX/XLSX/HTML 通过可选 `docs` 扩展（Docling），带解析缓存。
- 切段：按标题分单元、段落贪心装箱、超长段落按句切分、代码块按行切分、表格单独成段并重复表头、
  短段按父章节路径合并、确定性 `chunk_id` 与 `index_text`。
- 中文分词 `cjk_bigram`（单字 + 相邻两字 + 标识符拆分）与可选 `jieba`，BM25 倒排索引。
- 向量检索：bge-small-zh-v1.5 ONNX、CLS + L2、长文本滑窗、float16 存储、查询指令前缀、向量缓存复用。
- 融合：加权 RRF、标识符精确命中分层、每文档限段、确定性排序。
- 可选重排：ONNX 交叉编码器、温度/偏置校准、按名次加权、阈值过滤。
- 缺口清单：空结果与缺失标识符记录、去重计数、按次数/时间排序。
- 评测：JSONL 评测集、`hit_at_k`/`top1`/`mrr_at_k`/`answerable_return_rate`/`false_return_rate`。
- 三种入口：`ws` 命令行（文本与 JSON）、MCP stdio（4 个工具）、Python API，JSON 输出完全一致。
- 工具：模型导出 `tools/export_embedder.py`、基准 `tools/bench.py`、语料生成 `tools/make_fixtures.py`。
- 测试：170+ 个自动化测试，覆盖需求 A-01 ~ A-25（Docling 相关用例在缺扩展时跳过）。
- 开源配套：README、贡献指南、行为准则、安全策略、CI（Linux/macOS/Windows × Python 3.11–3.13）。

### Changed

- 检索、阅读、列表 API 使用 `SearchOptions` / `ReadOptions` / `ListDocsOptions` 聚合可选参数，每个函数参数不超过 5 个。
- 失败策略收紧：只有解析失败（`ParseError`）会被隔离并上报；缺模型、配置错误、写入失败、缓存损坏直接抛错，不做兜底或静默重试。
- 代码规范：注释中英双语、单行；方法/类之间 1 个空行；移除 MCP 1.x/2.x 双兼容与多余防御分支。

### Known issues

- 默认向量模型的 `models-v1` Release 尚未发布；`ws models download` 会明确报错，需使用
  `tools/export_embedder.py` 本地导出，或临时关闭 `dense`。
- Docling 解析路径未进入默认 CI（依赖体积大），维护者需在本地安装 `docs` 扩展后运行 `tests/test_docling.py`。

[Unreleased]: https://github.com/axclogo/AxcWenSuo/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/axclogo/AxcWenSuo/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/axclogo/AxcWenSuo/releases/tag/v0.2.1
[0.2.0]: https://github.com/axclogo/AxcWenSuo/releases/tag/v0.2.0
[0.1.0]: https://github.com/axclogo/AxcWenSuo/releases/tag/v0.1.0
