# 实现说明

本文给贡献者看：需求如何落到代码、索引里有什么、哪些不变量不能破坏。行为以
[REQUIREMENTS.md](REQUIREMENTS.md) 为准，本文只解释实现选择；使用方法见 [USAGE.md](USAGE.md)。

## 模块

| 模块 | 职责 |
| --- | --- |
| `config.py` | 全局配置与 `wensuo.yaml` 的加载、校验、合并（命令行 > 文件 > 默认值） |
| `errors.py` | `ConfigError`（退出码 2）、`WenSuoRuntimeError`（退出码 3） |
| `models.py` | 对外 dataclass；`to_dict()` 即第 8.2 节 JSON |
| `source.py` | 目录扫描、收纳规则、专题规则、变化检测 |
| `hashing.py` | 共用的文件 SHA-256 |
| `model_tokens.py` | 向量和重排共用的特殊记号契约 |
| `indexer.py` | 从解析结果生成索引段及词频 |
| `sync_state.py` | 同步完整性与结构化阶段错误 |
| `parsers/` | Markdown / TXT / CSV-TSV、可选 Docling；产出带偏移的 `Block` |
| `chunker.py` | 按标题分单元、装箱、拆分、表格、短段合并、`chunk_id` |
| `tokenizers.py` | `cjk_bigram`、`jieba`、标识符提取与命中判断 |
| `lexical.py` | BM25 打分（倒排在 SQLite） |
| `dense.py` | ONNX 编码、滑窗、float16 向量、暴力点积召回 |
| `rerank.py` | ONNX 交叉编码器、校准、阈值 |
| `search.py` | 过滤 → 双路召回 → 加权 RRF（含头名加分）→ 标识符分层 → 重排 → 限段 → top-k → 可选章节扩展 |
| `synonyms.py` | 查询同义词扩展（只影响关键词一路） |
| `store.py` | SQLite（WAL）、schema、文件锁、事务 |
| `gaps.py` | 缺口清单记录与读取 |
| `evaluate.py` | `ws eval` 指标 |
| `kb.py` | `KnowledgeBase` 门面：同步、检索、阅读、诊断 |
| `cli.py` | 入口层，不含检索逻辑；标准输出和错误输出固定为 UTF-8 |

## 索引目录

```text
<index_dir>/
  index.sqlite   # WAL 模式
  parsed/        # Docling 解析缓存：<文件SHA256>-<Docling版本>_a<适配层版本>.json
  lock           # filelock 文件锁
```

`index.sqlite` 的主要表：

| 表 | 内容 |
| --- | --- |
| `meta` | schema 版本、`chunk_sig`、`dense_sig`、`built_at`、段数、`avgdl` |
| `docs` | 文档行：doc_id、实际相对路径、标题、专题、标签、别名、大小、mtime、SHA-256、解析器版本、段数 |
| `chunks` | 段：`chunk_id`、正文、`index_text`、`title_path`、`location`、加权长度 `dl`、float16 向量 |
| `terms` / `postings` | 倒排表：`(term_id, chunk_pk) → tf_body, tf_meta` |
| `vector_cache` | 向量缓存：`(index_text 的 SHA-256, 模型身份) → float16 向量`，跨文档复用 |
| `doc_tags` / `chunk_ident` / `ident_run` | 标签过滤、标识符命中分层、全库标识符存在性 |
| `failures` | 解析失败缓存：原因、SHA-256（读不了的文件为空）、解析器版本、大小、mtime |
| `gaps` | 缺口清单：查询、过滤条件、入口、次数、首末时间 |

设计取舍：

- 不用 SQLite FTS5（默认不切中文），倒排表自实现；`df` 在查询时 `COUNT(*)`，避免增量同步时维护计数。
- 查询只读取查询词对应的倒排行，内存占用与库大小基本无关；`avgdl`、段数在元数据里。
- 向量直接存在 `chunks.vec`，查询时按过滤条件批量读出、`np.frombuffer(float16) → float32` 后矩阵乘。
- 标识符存在性用 `ident_run`（全库去重、引用计数），避免每次查询全表扫描 `index_text`。

## 同步流程

`KnowledgeBase._sync()`（持文件锁）：

1. 扫描目录，得到文件清单与被跳过清单；取不到文件信息的条目（如断开的符号链接）记为跳过，不中断。
2. 读取 `docs`，`docs - scan` 即删除；删除文档、段、倒排、向量、标签，以及不再被任何文档使用的解析缓存。
   已不存在或被排除的文件，其失败记录也一并删除。
3. 判断是否全量重建：`chunk_sig`（切段与分词配置、`title_weight`、`scope_rules`、切段版本）变化 → 重新切段；
   `dense_sig`（模型身份）变化或存在缺向量的段 → 重新计算向量。
4. 逐文件：解析器版本变化则重解析；版本相同且大小/mtime 相同则跳过；不同则算 SHA-256，哈希相同只更新时间戳；哈希变化才重新解析。
5. 解析失败（解码失败、CSV 格式错误、读不了文件）记录到 `failures`。之后先比大小和 mtime，再比哈希，
   解析器版本也不变就沿用失败记录、不重试；读不了的文件没有哈希，每次都重试。
6. 每个文件的增删改在一个 `BEGIN IMMEDIATE` 事务内完成；失败文件写入失败记录并删除旧段。
7. 收尾更新 `chunk_sig`、`dense_sig`、`built_at`、段数、`avgdl`。

## 切段（版本 3，沿用版本 2 装箱规则）

1. 按标题切成单元，单元末尾的分隔线丢弃。
2. 内容短于 `min_chars` 的标题单元前并到它的第一个子章节，标题作为上下文跟着内容走。
3. 单元按块装箱；当前段太短而下一块放不下时，按剩余长度切开下一块，避免只剩标题行的段。
4. 表格前紧邻的短段落作为表格标题，和表头一起在每个表格段开头重复；表格前的短前导段放到第一个表格段开头。
5. 最后把短于 `min_chars` 的段并入相邻段（同章节优先），不跨工作表或位置类型合并。

规则全文与理由见需求 6.3 节。

不变量：

- 文件是唯一事实来源；索引可随时删除重建，结果（含 `chunk_id` 与顺序）一致。
- 同一文档、同一配置、同一模型下 `chunk_id` 只由内容决定，不受其他文件影响。
- 读者在 WAL 下看到已提交数据；拿不到写锁时用旧索引查询并标记 `stale`。

## 检索流水线

严格按第 7.3 节顺序：

1. 过滤条件转 SQL（`Filters.where()`），在召回前生效。
2. 关键词 BM25 与向量点积各取 `candidates`（默认 50）。关键词一路先去掉查询里的疑问词（FR-504），
   向量一路、标识符和同义词匹配用原始查询。
3. 加权 RRF 加关键词头名加分：`Σ w_i / (20 + rank_i) + bonus`（FR-602）。
4. 查询含标识符时按“段内命中的不同标识符个数”分层；层内按融合分排序。
5. 配置了重排时取前 `rerank.top_k`，`p = sigmoid(logit / temperature + bias)`，
   `final = w × s_ret + (1 − w) × p`（`w` 按名次 0.75/0.60/0.40），丢弃 `p < min_score`。
6. 层内排序、每文档最多 `max_per_doc` 段、截取 `top_k`、从 1 编号。
7. 开启章节扩展时，把结果正文换成同一 `title_path` 的连续段（FR-605）。
8. 计算 `missing_identifiers`（全库 `ident_run`，子串加边界判断），结果为空或缺标识符时写缺口清单。

所有排序在分数相同时按 `chunk_id` 升序，保证确定性。

## 失败策略

- 只有 `ParseError` 会在同步中被隔离：记录到 `failures`、继续其它文件（FR-206）。读不了文件的 `OSError` 在解析器入口转成 `ParseError`。
- 缺模型、配置错误、数据库写入失败、缓存损坏、Docling 模型资产缺失等一律直接上抛，不降级、不静默重试。
- 允许的显式策略：索引目录文件锁的超时/重试、解析失败缓存（哈希 + 解析器版本不变才不重试）、
  向量缓存（文本哈希 + 模型身份）。这些策略都有明确的用户可见语义，不掩盖错误。

## 线程与并发

- 一个 `KnowledgeBase` 对应一个线程（文档明示）。
- 写操作由索引目录下的 `lock` 文件串行化：自动同步不等待，拿不到锁返回 `stale: true`；
  `ws sync` 最多等待 60 秒。
- 数据库初始化对短暂的锁冲突做有限重试；WAL 允许读写并行。

## 扩展点

- **解析器**：实现 `parse_*` 返回 `ParsedDocument`，注册扩展名与 `parser_version_for()`；块必须带
  字符偏移，行号/页码等位置按 `Location` 表达。
- **分词器**：实现 `Tokenizer` 接口并加入 `TOKENIZER_NAMES`；查询与文档必须走同一分词器。
- **重排模型**：只依赖 `model.onnx`、`tokenizer.json`、`model_meta.json`，不写死模型架构。
- **向量模型**：默认模型身份 = 文件名 + 两个文件的 SHA-256；换模型会自动重算全部向量。

## 测试策略

- 单元测试覆盖分词、解析、切段、过滤、指标；集成测试用临时目录跑真实同步/检索。
- 假模型：用 `onnx` 在运行时生成固定行为的向量模型与重排模型（`tests/helpers.py`），
  不把二进制模型放进仓库。
- 公开语料：`tests/fixtures/corpus/`（虚构内容），由 `tools/make_fixtures.py` 生成。
- Docling 相关用例在未安装 `docs` 扩展时跳过；CI 另有一个安装 `docs` 扩展的任务。PDF 页码用例还需要版面模型资产，默认跳过。
- 并发：两个进程同时同步、持锁查询 `stale`、索引完整性检查。


## SDK 集成

- `sync_state.py` 聚合同步完整性及结构化阶段错误，不承担同步或存储编排。
- `meta.sync_state` 在同步写入前设为 running_or_interrupted，收尾设为 complete；
  `meta.sync_issues` 存扫描入库问题，解析失败继续复用 failures。进程中断不清除标记。
  索引协议为 4，初始化时原子写入同步标记；不支持旧索引，缺失状态属于损坏。
- 严格搜索持索引写锁完成同步、完整性检查及检索；普通搜索保留 stale 策略。
  两种模式的检索读取都包在同一个 WAL 只读事务中，缺口记录在该读事务退出后执行。
- SearchOptions 控制同步、严格策略、缺口记录、候选数量、诊断及缺失标识符检查范围，
  不修改实例 Config。SearchHit/ChunkDetail 的来源哈希复用 docs.sha256。
- 实例入口检查创建线程、关闭及重入状态；外部异步示例由单个工作线程管理完整生命周期，
  不向引擎注入线程池或关闭 SQLite 线程检查。Docling 转换器也由实例持有，close 释放，无全局共享。
- 完整调用契约见 [使用指南第 13 节](USAGE.md#13-python-sdk-集成契约)与 [需求规范第 14 节](REQUIREMENTS.md#14-python-sdk-集成契约)。

## 协议与失败边界

- 当前索引协议为 4；版本不符立即失败并要求显式重建，不迁移旧结构或合成缺失同步状态。
- Markdown 文件头无效按 ParseError 处理；缓存/索引 JSON 损坏不补空字段，模型契约不做猜测。
- Docling 适配层按当前公开类型分派文本与表格；非文本容器/图片不生成文本块。
  Excel 位置来自零起始、右开区间的来源坐标，缺失时返回 section，不推算行号。
- 解析器版本与 docs.parser 比较，变化即重解析；转换器资源和模型资源均绑定 KnowledgeBase 生命周期。

## 全量重建

`KnowledgeBase.rebuild` 是类方法，先解析配置并持写锁，再调用 `Store.rebuild` 原地重置派生存储，
创建临时知识库实例并复用 `_sync` 与完整性检查，最后关闭实例并释放锁。调用方无需先打开不兼容的旧索引。
Store 的重置不解释旧 schema，只事务化删除用户表/视图并建立当前 schema，随后清理 parsed 缓存。
SQLite 数据库文件和 WAL 保持原位，避免替换文件导致现有连接指向不同索引；无旧版适配或自动迁移。
重置提交即失去旧索引和 gaps，后续清缓存/同步失败保留 incomplete 状态；模型与源文件不属于清理范围。
