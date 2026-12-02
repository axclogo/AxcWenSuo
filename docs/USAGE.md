# 使用指南

本文讲怎么装、怎么用、怎么配。行为细节以 [REQUIREMENTS.md](REQUIREMENTS.md) 为准；实现原理见
[ARCHITECTURE.md](ARCHITECTURE.md)。

## 1. 安装

需要 Python 3.11 ~ 3.13，推荐用 [uv](https://docs.astral.sh/uv/)。

```bash
uv add axc-wensuo              # 核心：Markdown、TXT、CSV/TSV 及基础源码/配置文本
uv add "axc-wensuo[docs]"      # 另加 PDF、DOCX、PPTX、XLSX、HTML 解析
```

| 安装内容 | 体积 |
| --- | --- |
| 核心包和依赖（numpy、onnxruntime、tokenizers、PyYAML、filelock） | 约 135 MB |
| 默认向量模型 | 95 MB |
| `docs` 扩展（Docling，会带入 torch） | 1 GB 以上 |

`docs` 扩展第一次解析 PDF 时，Docling 会下载版面和表格模型（需要网络），之后离线可用；也可以按 Docling
文档预置 `DOCLING_ARTIFACTS_PATH`。未安装扩展时，这些格式的文件记为"跳过：缺少 docs 扩展"，其余文件照常可用。

从源码开发见 [CONTRIBUTING.md](../CONTRIBUTING.md)。

## 2. 准备向量模型

向量检索默认开启，需要先下载一次模型：

```bash
uv run ws models download
```

模型来自本仓库 Release [`models-v1`](https://github.com/axclogo/AxcWenSuo/releases/tag/models-v1)
（`bge-small-zh-v1.5` 的 ONNX 版本），默认存到 `~/.cache/wensuo/models/`，下载后校验 SHA-256，不一致报错。
查询时发现缺模型只报错提示执行该命令，不会自动联网。

网络受限时：

- **自己导出**：结果与 Release 逐字节相同，torch 等只临时安装，不进项目依赖。
  ```bash
  uv run --no-project --python 3.13 --with torch --with transformers --with onnx --with onnxruntime \
      --with huggingface_hub python tools/export_embedder.py --output dist/models/bge-small-zh-v1.5
  ```
  然后在 `wensuo.yaml` 中把 `models_dir` 指向 `dist/models`（目录结构
  `<models_dir>/bge-small-zh-v1.5/{model.onnx,tokenizer.json}`）。
- **拷贝**：把别处下载好的两个文件按上面的目录结构放好，同样配置 `models_dir`。
- **只用关键词**：在 `wensuo.yaml` 写 `dense: {enabled: false}`，不需要模型。

## 3. 基本概念

| 概念 | 说明 |
| --- | --- |
| 知识库 | 一个根目录及其下被收纳的文件 |
| 文档 `doc_id` | 相对根目录的路径，用 `/` 分隔 |
| 段 `chunk` | 检索和返回的最小单位，按标题层级切出 |
| 章节路径 `title_path` | 段所在的标题链，例如 `["部署指南", "环境变量"]` |
| 专题 `scope` | 每篇文档恰好属于一个专题，用于过滤（规则见第 6.3 节） |
| 索引目录 | 默认 `<根目录>/.wensuo/`，可随时删除，下次查询自动重建，结果一致 |

核心收纳的扩展名：`.md`、`.markdown`、`.txt`、`.csv`、`.tsv`、`.py`、`.js`、`.ts`、`.json`、`.yaml`、`.yml`、`.toml`、`.rst`；后八种按纯文本解析，保留行号，不分析语言语法。装了 `docs` 扩展再加 `.pdf`、`.docx`、`.pptx`、
`.xlsx`、`.html`、`.htm`。总是跳过：以 `.` 开头的文件和目录、`node_modules/`、`__pycache__/`、超过 `max_file_mb`
的文件。文件符号链接会跟随，目录符号链接不跟随。

## 4. 命令行

```bash
cd ~/Documents/notes                  # 不给 --root 时用当前目录
ws search "配置项的 cache_dir 字段"
ws search "部署 环境变量" --top-k 10 --scope 运维 --format json
ws read "参考/配置.md" --section "配置项 > 字段说明"
ws doctor                              # 文档数、段数、跳过和解析失败的文件、模型状态
ws gaps                                # 查不到结果的查询
```

完整用法：

```text
ws [--root PATH | --kb NAME] <命令> [选项]

ws search QUERY [--top-k 5] [--scope S]... [--path-prefix P] [--tag T]...
                [--file-type EXT]... [--modified-after YYYY-MM-DD] [--min-score F]
                [--max-chars 800] [--expand-section] [--format text|json] [--no-sync] [--threads N]
ws read DOC_ID [--section "标题 > 子标题"] [--offset 0] [--max-chars 20000]
               [--format text|json] [--no-sync]
ws show CHUNK_ID [--format text|json]
ws docs [--scope S]... [--path-prefix P] [--format text|json] [--no-sync]
ws scopes [--format text|json]
ws sync [--threads N] [--format text|json]
ws doctor [--format text|json]
ws gaps [--limit 50] [--format text|json] [--clear]
ws eval QUERIES.jsonl [--modes lexical,dense,fused,rerank] [--k 5] [--format text|json]
ws models download [--force]
ws --version
```

- `--root` 和 `--kb` 都不给时，用全局配置的 `default`，没有则用当前目录。
- `search`、`read`、`docs` 默认先增量同步；`--no-sync` 跳过同步。
- `--expand-section`：结果正文换成命中段所在章节的全部内容，适合直接交给大模型。
- 标准输出和标准错误一律 UTF-8，Windows 代码页下也一样。

退出码：

| 退出码 | 含义 |
| --- | --- |
| 0 | 成功（`doctor` 发现解析失败文件也返回 0） |
| 1 | `search` 无结果；`read`、`show` 找不到对象 |
| 2 | 参数或配置错误 |
| 3 | 运行错误：缺模型、缺扩展、索引损坏、锁超时、下载或校验失败 |

`--format json` 时错误也以 `{"schema_version": 1, "error": {"code": 2, "message": "…"}}` 写到标准输出。
各命令的 JSON 结构见需求文档第 8.2 节。

## 5. Python API

```python
from axc_wensuo import Filters, KnowledgeBase, ReadOptions, SearchOptions

with KnowledgeBase('/data/docs') as kb:            # 或 KnowledgeBase.open('notes') 按全局配置名字打开
	report = kb.sync()                              # 可选：显式同步，返回新增、修改、删除、失败的文件
	result = kb.search('配置项的 cache_dir 字段', top_k=5, scope=['参考'])
	for hit in result.results:
		print(hit.rank, hit.doc_id, hit.title_path, hit.location.to_dict(), hit.text[:100])
	print(result.missing_identifiers)              # 查询里在知识库中不存在的标识符

	filtered = kb.search('部署', options=SearchOptions(
		filters=Filters(tags=('运维',), file_types=('md',), path_prefix='手册/'),
		max_chars=400,
		expand_section=True,
	))
	doc = kb.read('参考/配置.md', section='配置项 > 字段说明', options=ReadOptions(max_chars=5000))
	if result.results:
		chunk = kb.show(result.results[0].chunk_id)
	docs = kb.list_docs(scope=['参考'])
	print(result.to_dict())                         # 与命令行 --format json 完全相同
```

- 返回对象都是 dataclass，`to_dict()` 的结构与命令行 JSON 一致。
- **一个实例只在一个线程里用**。Web 服务请按请求或按线程各开一个实例；多个实例或进程共享索引时，写入由锁串行化；严格查询可能遇到锁冲突，详见第 13 节。
- 异常：`ConfigError`（参数或配置错误）、`WenSuoRuntimeError`（运行错误），都继承 `WenSuoError`。

## 6. 配置

### 6.1 知识库配置 `<根目录>/wensuo.yaml`

全部字段可选，以下为默认值。未知字段、类型错误、取值越界都会报错并指出字段路径。

```yaml
name: null                  # 显示名，默认根目录名
index_dir: null             # 默认 <根目录>/.wensuo/
models_dir: null            # 默认 ~/.cache/wensuo/models/
threads: null               # 默认 max(1, CPU 核数 // 2)
include: []                 # glob，相对根目录；**/ 匹配零层或多层目录；空 = 收纳所有支持的扩展名
exclude: []                 # 优先于 include
max_file_mb: 50
scopes: {}                  # 专题描述，例如 {参考: 配置字段说明}
scope_rules: []             # 例如 [{glob: "**/*配置*", scope: 参考}]
chunk: {max_chars: 1200, min_chars: 80}
lexical: {tokenizer: cjk_bigram, title_weight: 2, k1: 1.2, b: 0.5}
dense: {enabled: true, model: bge-small-zh-v1.5}
fusion: {w_lexical: 1.0, w_dense: 0.25, candidates: 50, max_per_doc: 3}
rerank: {model_dir: null, top_k: 30, min_score: null}
```

改 `chunk`、`lexical`、`scope_rules` 后，下一次同步会自动全部重新切段；换向量模型会自动重算全部向量。

### 6.2 全局配置

`~/.config/wensuo/config.yaml`（Windows：`%APPDATA%\wensuo\config.yaml`），用来给知识库起名字：

```yaml
default: notes
kbs:
  notes: ~/Documents/notes
  manuals: /data/manuals
```

之后可以用 `ws --kb manuals search ...` 或 `KnowledgeBase.open('manuals')`。

### 6.3 专题规则

每篇文档的专题按顺序取第一个命中的：

1. Markdown 文件头 YAML 的 `scope` 字段；
2. `scope_rules` 中第一个 glob 匹配的规则；
3. 文档所在的第一级子目录名；
4. 直接在根目录下的文档为 `_root`。

Markdown 文件头还可以写 `title`、`tags`、`aliases`：`title` 作为文档标题，`title` 和 `aliases` 参与关键词检索，
`tags` 用于过滤。

### 6.4 同义词

`<根目录>/synonyms.yaml`，每行一组：

```yaml
- [登录, 登陆, sign in]
- [配置, 设置]
```

查询命中组内任一词时，组内其他词并入关键词查询。只影响关键词一路，改完不需要重建索引。

## 7. 过滤

| 过滤 | 命令行 | 规则 |
| --- | --- | --- |
| 专题 | `--scope S`（可重复，"或"关系） | 精确匹配 |
| 路径前缀 | `--path-prefix P` | `doc_id` 的字符串前缀，区分大小写，不做目录边界处理 |
| 标签 | `--tag T`（可重复，须全部包含） | 区分大小写 |
| 文件类型 | `--file-type md`（可重复） | 带不带点都行，不区分大小写 |
| 修改时间 | `--modified-after 2026-01-01` | 文件修改时间 ≥ 本地时区当日 0 点 |

不同种类的过滤条件之间是"与"关系，在召回之前生效。

## 8. 分数、重排与"查不到"

- 默认（不重排）：`score_kind` 为 `rank_only`，分数为融合分，不能用于重排或阈值过滤；最终顺序以 results/rank 为准，传 `--min-score` 会报参数错误。
- 配置 `rerank.model_dir` 后开启重排：`score_kind` 为 `calibrated`，分数是校准概率，`--min-score` 过滤掉低于阈值的结果，
  全部低于阈值时返回空（退出码 1）。模型目录要有 `model.onnx`、`tokenizer.json`、`model_meta.json`，规格见需求文档第 7.4 节；
  `model_meta.json` 没有 `default_min_score` 时，阈值须由 `rerank.min_score` 或 `--min-score` 给出。
- `missing_identifiers`：查询里的英文标识符（如 `cache_dir`、`v2.1`）在知识库所有段里都没出现过，说明知识库缺这块内容，
  或者要换个说法。
- 缺口清单：结果为空或有缺失标识符的查询会记下来，`ws gaps` 按次数列出，用来决定补哪些文档。

## 9. 接入示例

### 9.1 上传文档 + 搜索的 Web 服务

文索只负责增量更新和搜索；上传、权限、页面由你的服务负责。

```python
from pathlib import Path

from axc_wensuo import KnowledgeBase, SearchOptions

ROOT = Path('/data/kb')

def save_upload(name: str, data: bytes) -> None:
	(ROOT / name).write_bytes(data)               # 存进知识库目录即可
	with KnowledgeBase(ROOT) as kb:
		kb.sync()                                  # 放到后台任务里：只解析、向量化新文件

def search(query: str) -> dict:
	with KnowledgeBase(ROOT) as kb:
		return kb.search(query, top_k=5, options=SearchOptions(sync=False)).to_dict()
```

- 示例使用 `sync=False`，只读取已建索引，不尝试同步，也不据此设置 stale；索引未建立时会报错。
- 一次上传大量文档时，先在后台跑完 `kb.sync()` 或 `ws sync`，再开放搜索。

### 9.2 给 AI agent 用

文档放到固定目录，agent 通过命令行调用：

```bash
ws --root /data/kb search "接口超时怎么排查" --top-k 5 --format json
ws --root /data/kb read "运维/接口.md" --section "接口 > 超时" --format json
```

上述 search/read 命令默认自动增量同步。需要 MCP 的客户端，可以用 Python API 自己包一层。

## 10. 评测自己的知识库

评测集是 JSONL，每行一个对象：

```json
{"id": "q1", "query": "……", "relevant": [{"doc_id": "a/b.md", "title_path": ["标题"]}], "k": 5}
{"id": "q2", "query": "……", "no_answer": true}
```

```bash
ws eval eval/queries.jsonl --modes lexical,dense,fused --k 5 --format json
```

输出每种模式的 `hit_at_k`（前 k 条有相关）、`top1`、`mrr_at_k`、`answerable_return_rate`、`false_return_rate`。
建议用十几到几十个常用问题先试一遍，再决定要不要调 `fusion`、`lexical` 参数。

## 11. 性能与规模

向量召回采用暴力点积，设计规模上限约 10 万段；实际容量取决于可用内存、向量维度和延迟要求。
`--threads N` 或配置 `threads` 控制推理线程数。应分别测量首次索引、单文件更新、无变化同步和查询延迟，
不要把纯关键词基准当作模型推理性能。

在源码目录运行可复现的合成语料基准：

```bash
python tools/bench.py --chunks 2500 --queries 200 --threads 1 --sync-files 10000 --json
```

比较前后版本时保持硬件、语料、线程数和配置一致，多次运行并记录波动；实际资料的质量评测见第 10 节。

## 12. 常见问题

| 现象 | 处理 |
| --- | --- |
| `向量模型未就绪` | 执行 `ws models download`，或配置 `models_dir`，或写 `dense: {enabled: false}` |
| PDF、Office 文件出现在 `doctor` 的跳过列表 | 安装 `axc-wensuo[docs]` |
| 某个文件出现在 `doctor` 的失败列表 | 看失败原因（编码、权限、CSV 格式）；修好文件后下次同步会自动重试 |
| `索引版本不兼容` | 关闭现有实例，调用 `KnowledgeBase.rebuild(root)` 全量重建 |
| 结果带 `stale: true` | 另一个进程正在同步，本次用的是已有索引；稍后再查即可 |
| 搜不到但确定有 | 看 `missing_identifiers` 和 `ws gaps`；加同义词，或用 `--expand-section` 看完整章节 |

## 13. Python SDK 集成契约

本节说明公开 API 的调用契约与边界，对应需求 SDK-01～SDK-10。

### 13.1 接口选择

| 目的 | 公开接口与边界 |
| --- | --- |
| 完整同步后查询 | `SearchOptions(strict=True)` 在同一写锁内同步、检查完整性并查询 |
| 单独管理同步 | `sync(strict=True)`、`sync_status()`；分开的调用不构成一个事务 |
| 全量重建 | `KnowledgeBase.rebuild(root)`；清空派生索引、缓存及 gaps 后严格同步 |
| 异步调用 | 单工作线程管理实例生命周期；完整示例见第 13.3 节 |
| 保留最终排名 | 保存 `results` 顺序和 `rank`，不按 `score` 重新排序 |
| 请求级召回与诊断 | `SearchOptions(candidates=..., diagnostics=True)` |
| 限定检索范围 | `Filters`；所有条件在候选召回前生效，不支持任意 metadata 查询 |
| 检查阅读版本 | `ReadOptions(expected_sha256=hit.doc_sha256)` |
| 关闭查询写入 | `SearchOptions(sync=False, record_gaps=False)`；实例初始化和关闭仍可能写文件 |

### 13.2 同步完整性与严格查询

```python
from axc_wensuo import KnowledgeBase, SearchOptions, SyncError

with KnowledgeBase('/data/docs') as kb:
	try:
		result = kb.search('cache_dir 字段', options=SearchOptions(strict=True, diagnostics=True))
	except SyncError as exc:
		print(exc.stage, exc.may_have_changes)
		for issue in exc.issues:
			print(issue.doc_id, issue.stage, issue.reason)
		raise
	print(result.sync_status.to_dict())
```

严格搜索在同一把索引写锁内执行“同步 → 检查完整性 → 查询”，锁立即获取失败就抛错。
`strict=True` 与 `sync=False` 组合报 `ConfigError`。显式 `sync(strict=True)` 默认最多等锁 60 秒，
`wait=False` 则立即失败。`SyncError` 继承 `WenSuoRuntimeError`，可用 `to_dict()` 取得结构化错误；
配置/参数错误仍是 `ConfigError`。阶段包括 `lock/rebuild/scan/delete/model/parse/embedding/index/write/finalize/sync/completeness`。
结构非法的请求在同步前拒绝。解析失败汇总在 `completeness` 错误中，每个 issue 自带 `parse` 阶段；只获取锁失败时 `may_have_changes=False`，
其他阶段保守标记为 True，它不代表已改动文件的精确清单。

普通模式保留解析失败隔离。两个状态要分别读取：

- `stale=True`：本次自动同步未拿到锁，使用已经存在的索引。
- `sync_status.incomplete=True`：索引尚未建立、同步未完成，或存在未成功入库资料。
- `sync_status.state`：`not_built`、`running_or_interrupted`、`complete`。最后一个只说明同步收尾完成，
  仍需看 `incomplete` 和 `issues`，因为解析失败可以被隔离。
- `sync_status.issues`：文件、原因和阶段。解析失败、缺少 docs 扩展、取不到文件信息、显式 include 命中的
  不支持格式都使严格模式失败。用户配置的 include/exclude、大小限制、隐藏文件等收纳规则仍然有效。
  空文档按既有规则入库为零段，不视作解析失败；完整不等于任何问题都有答案。

可通过公开 API 拆开管理同步与查询：

```python
with KnowledgeBase('/data/docs') as kb:
	report = kb.sync(strict=True)
	assert report.complete
	status = kb.sync_status()  # 不扫描，不写入
	result = kb.search('部署', options=SearchOptions(sync=False, record_gaps=False))
```

拆开的三次调用**不具备跨调用的原子性**：其他写入者可能在中间提交。需要一次调用保障时使用严格搜索。
所有搜索在单个 SQLite WAL 读快照内读取完整性状态、两路召回、分层及结果正文；普通模式允许其他进程
在此期间继续提交，严格搜索则一直持写锁。保证只覆盖遵守索引锁的文索写入者，不包括外部直接修改数据库，
也不是整个文件系统的快照。调用方若要求所有源文件来自同一发布版本，应在独立目录准备完毕后提供给引擎。

事务边界：单篇文档的删除旧段、写入新段、倒排和标签更新原子提交；解析失败记录及旧段删除也是原子操作。
整次同步不回滚此前已提交的文件，向量和解析缓存也可能先写入。同步开始写入未完成标记，收尾才标记完成；
异常/进程中断后重新打开仍会看到未完成状态，下一次同步可继续修复。锁释放不代表同步成功。
`sync=False` 只跳过同步，不证明源文件未变化；无已建索引时报错。

全量重建使用类方法，旧索引不能打开时也可直接调用：

```python
from axc_wensuo import KnowledgeBase

# Stop requests and close existing instances first. 先停止请求并关闭已有实例。
report = KnowledgeBase.rebuild('/data/docs')
assert report.complete

with KnowledgeBase('/data/docs') as kb:
	result = kb.search('部署', options=SearchOptions(sync=False, record_gaps=False))
```

`KnowledgeBase.rebuild(root, *, config=None, wait=True, progress=None)` 返回 `SyncReport`，
始终要求完整同步，解析失败也抛 `SyncError`。`config` 可指定索引目录及线程数，`progress(done, total)`
沿用同步回调；默认最多等锁 60 秒，`wait=False` 立即失败。它管理内部实例的创建、同步和关闭。
参数错误为 ConfigError；调用方 progress 回调抛出的异常及取消信号保持原样上抛，重建锁与内部实例仍会收尾。

重建持同一把索引写锁完成“重置数据库 → 清理解析缓存 → 完整同步”。清除全部索引、向量缓存、
失败记录、同步状态和 gaps，重新解析全部源文件并生成向量；需要保留的 gaps 应提前通过公开 API 导出。
源文档、配置、模型和索引目录中的其他文件不删除。index_dir 不能是源目录或其父目录，模型不能放在 parsed 内。

这是显式维护操作，调用前停止请求并关闭已有实例，升级时必须停止所有旧版本进程。
锁串行化遵守同一锁的写入者，不负责停止其他进程。数据库原地重建，不删除 SQLite/WAL/SHM 文件，
已存在的 WAL 读快照可继续读旧数据，不会因替换文件产生分离的数据库连接。
重置表结构在一个事务内提交，缓存清理及后续逐文件同步不与其组成整库事务；失败不会恢复旧索引。
重置后持久化 running_or_interrupted，收尾仍有问题时 incomplete=True；修复原因后可再次 rebuild。
SQLite 文件本身已无法读取、权限或存储故障会明确报 rebuild 阶段错误，不冒充恢复成功。

### 13.3 线程、取消与关闭

实例只能在创建它的线程里使用和关闭，也不能从 progress 回调重入同一实例。跨线程、重入、关闭后调用
均明确抛 `WenSuoRuntimeError`；`close()` 同线程幂等，进行中不能关闭。关闭数据库后释放向量、重排与 Docling 转换器引用。
建议每个工作线程复用一个实例；需要并行时每个线程各自创建实例，模型内存也各占一份。

最简单的异步调用是在同一个同步函数里完成全部生命周期：

```python
import asyncio
from axc_wensuo import KnowledgeBase, SearchOptions

def search_in_worker(root, query):
	with KnowledgeBase(root) as kb:
		return kb.search(query, options=SearchOptions(strict=True))

async def search_async(root, query):
	return await asyncio.to_thread(search_in_worker, root, query)
```

不能先在事件循环线程创建 kb，再 `to_thread(kb.search, ...)`。上述示例每次加载实例；
长期复用、限制排队及可靠关闭的完整调用方封装见 [examples/async_sdk.py](../examples/async_sdk.py)，
它只依赖 Python 标准库，测试覆盖创建、使用、关闭同线程，以及排队、取消和后台失败。

```python
import asyncio
from examples.async_sdk import AsyncSearch  # 将仓库示例复制到调用方工程；不属于安装包 API

async def main():
	async with AsyncSearch('/data/docs', max_pending=8) as host:
		result = await host.search('部署流程')
		print(result.to_dict())

asyncio.run(main())
```

该封装绑定一个事件循环，单工作线程串行处理，最多 8 个已提交任务（含执行中任务），超出者在事件循环等待。
等待空位时取消不会提交工作；提交之后超时/取消只停止调用方等待，已排队和执行中的同步、推理、数据库操作
继续执行，仍可能修改索引或 gaps。`aclose()` 拒绝新请求，把关闭操作排在已提交工作之后，等待线程结束；
被取消等待的查询若在后台失败，关闭时与关闭错误一起通过异常组报告（普通异常为 `ExceptionGroup`）；
取消后成功完成的结果会及时释放。不要用超时后立即 `kb.close()` 清理后台工作。
关闭前应停止提交新请求，并 await 已取消的调用方任务，使取消处理完成。
若 `aclose()` 自身被取消，收尾任务继续运行，调用方必须再次 `await host.aclose()` 后再关闭事件循环。
SDK 没有抢占式终止推理、同步或数据库操作的接口。

### 13.4 排名、候选数与诊断

`results` 的数组顺序和连续的 `rank=1,2,...` 是最终权威排名。下游保存 rank 并按它展示；
不要按 score 重新排序，也不要把不同查询的 rank 或融合分混在一起排序。

| 场景 | score | min_score |
| --- | --- | --- |
| lexical / dense / fused（无重排） | 加权 RRF 融合分，含关键词头名加分；不是原始 BM25 或余弦分 | 只允许 None；0 和正数均报错 |
| 启用重排 | 校准概率 p；最终排序还受标识符层和名次融合影响 | None 取配置，再取模型默认值；都缺失时报错。0 是显式零阈值，正数过滤 p 小于该值的结果 |

重排概率可按模型校准前提作阈值，不能假定它跨模型、跨领域具有相同置信度。`sources.lexical/dense`
表示各路召回名次，`sources.rerank` 为概率。启用重排后高概率结果也可能排在低概率结果之后，属于公开契约。

```python
from axc_wensuo import Filters, SearchOptions

result = kb.search('部署', top_k=8, options=SearchOptions(
	candidates=100,
	diagnostics=True,
	filters=Filters(doc_ids=('手册/部署.md', '手册/升级.md')),
))
print(result.diagnostics.to_dict())
print(result.sync_status.to_dict())
```

`candidates` 是两路**各自**召回上限，候选并集最多是其两倍；`rerank.top_k` 是实例配置的重排输入上限，
搜索 `top_k` 是最终返回上限，受每文档限段和概率阈值影响，可能不足。请求覆盖不会修改共享配置。
诊断包含实际 `mode`、请求候选上限、两路实际候选数、去重候选数、`rerank_enabled`、
`rerank_executed`、`rerank_inputs`、`returned`、规范化过滤条件及标识符检查范围。
无候选时重排可以已启用但未执行。空结果仍保留 `stale/score_kind/missing_identifiers/sync_status/diagnostics`。

### 13.5 过滤与元数据边界

```python
from axc_wensuo import Filters, SearchOptions

filters = Filters(
	doc_ids=('手册/部署.md', '手册/升级.md'),  # 精确匹配，单个 ID 用单元素元组
	tags=('指南', '示例'),                 # 全部满足
	tags_any=('安装', '配置'),               # 至少一个满足
	file_types=('md', 'txt'),                # 任一种格式
)
result = kb.search('cache_dir', options=SearchOptions(filters=filters, missing_scope='filtered'))
```

不同字段之间全部为 AND；scope、doc_ids、file_types、tags_any 内部为 OR；tags 内部为 AND。
空集合表示不限制，不表示匹配空集。doc_ids 按 NFC 归一、区分大小写的完整相对路径匹配；
`%/_` 没有通配符意义。不支持的字段由构造函数明确抛 TypeError，非法类型抛 ConfigError，不做静默忽略。
所有条件在两路召回取 candidates 之前生效，不是结果后过滤。

不支持自定义 metadata 的等值、集合操作。Markdown 头部的 title/aliases 参与关键词元信息，
标签写入 `doc_tags`，scope 根据既定规则确定；其他头部字段不进入可查询元数据索引。
SDK 也没有运行期替某篇文件附加任意 metadata 的接口。scope/tags 是内容过滤，不提供认证或授权，
调用方不能将其当作安全隔离边界。

`missing_scope='global'` 是默认值：在整个索引中查找标识符，即使当前过滤集合没有它也不报缺失。
`'filtered'` 则在过滤后的**全部段**内检查，不只看召回候选或 top-k；过滤后没有任何段时会将所有查询标识符列为缺失。

### 13.6 出处、版本和阅读

每个命中始终带 doc_id、chunk_id、title_path、location、truncated、expanded、doc_sha256。
`doc_sha256` 是源文件字节的 SHA-256；search/show 使用索引记录的版本，read 使用实际读取的版本。
更新后未变段可以保留 chunk_id，但整篇文档哈希仍会变化。

```python
from axc_wensuo import ReadOptions

if result.results:
	hit = result.results[0]
	current = kb.read(hit.doc_id, options=ReadOptions(expected_sha256=hit.doc_sha256))
# 版本不同抛 WenSuoRuntimeError；对象已删除/不在索引中时返回 None。
```

`show()` 不自动同步，返回当前索引中的该段；同步替换/删除后旧 chunk_id 返回 None。
`read()` 默认先同步后读当前源文件；`sync=False` 也读源文件，不是历史版本读取接口。
返回标题/标签来自这次解析的文件，哈希与正文关联；读前后检测到文件变化会报错。
这不是源文件锁或历史版本存储，需要历史内容的调用方应自行按哈希保留文件。

章节扩展保留命中段的 chunk_id、rank、score，正文为同 title_path 的连续段拼接，location 为整段扩展范围；
max_chars 对扩展后的文本截断，truncated 为 True 时 location 仍覆盖扩展全文，不是截断片段的精确范围。
不同位置类型或不同工作表无法形成单一精确范围时使用 `{'kind': 'section'}`，不伪造页码或跨表行号。

### 13.7 查询副作用与索引维护

`SearchOptions(sync=False, record_gaps=False)` 在已初始化实例上的搜索不写索引、解析缓存、gaps，
`entry` 仅用于标识 api/cli 来源，不控制写入；`entry='eval'` 等非法值直接抛 ConfigError。
正式 `kb.evaluate()` / `ws eval` 仍然不记录缺口。搜索仍会读取配置资源、模型、SQLite 并可能加载模型到内存；
索引不存在、向量检索时索引任一段缺向量或模型身份不符时明确报错，使用显式 `sync()` 修复。

| 操作 | 可能的写入或其他副作用 |
| --- | --- |
| 构造 KnowledgeBase | 创建索引目录、初始化 SQLite/schema、管理 WAL/SHM |
| 默认 search / read / list_docs / list_scopes | 自动同步、索引和缓存写入、解析失败或空文档日志；search 还可能写 gaps |
| search(sync=False) | 仍可能写 gaps；与是否有结果无关，缺失标识符也会触发 |
| search(sync=False, record_gaps=False) | 查询代码无数据库/解析缓存/缺口写入；无主动日志输出 |
| read(sync=False) | 仍可能生成 Docling 解析缓存，不属于无写入搜索选项 |
| close() | 关闭 SQLite 可能触发 WAL 清理或检查点；释放模型引用 |

不提供物理只读连接，不承诺构造到关闭全过程零文件写入，也不使用 `immutable=1` 绕过活动 WAL 的一致性。
调用方需要只读挂载支持时，应另行定义索引发布及 WAL 生命周期契约。

索引协议不兼容时不会自动迁移。先停止请求并关闭所有已有实例，按需通过原版本公开 API 导出 gaps，
再调用 `KnowledgeBase.rebuild(root)`；有自定义索引目录时传入相同配置。成功后重新创建实例。
重建会清空 gaps，失败可能已经清空或部分写入索引；完整流程与事务边界见第 13.2 节。
不要手改 schema_version，也不要混用不同协议的实例。各版本接口变化见 [变更日志](../CHANGELOG.md)。

### 13.8 调用方集成约定

将 SDK 接入应用或合并多个检索来源时，请求模型、结果模型和资源管理应遵循以下约定：

- **排名**：单来源保留后端结果顺序，不再按 score 排序。多来源可以制定独立的融合策略，例如基于各路
  权威名次做 RRF；保留来源 ID、来源内 rank、原 score/score_kind，调用方最终名次及融合分单独表示。
  去重键需包含知识库/来源身份，不能仅按可能跨库重复的 doc_id 或 chunk_id 合并。
- **状态**：stale、sync_status、missing_identifiers 是响应状态，不依附命中条目，也不因关闭应用诊断或空结果丢失。
  多来源按来源分别保存状态；不得将不同来源的 missing_identifiers 直接并集后宣称全局缺失。
  失败来源不能被另一路成功结果掩盖成完整成功，处理策略须明确。
- **引用**：结构化结果保留文档/段 ID、位置、标题路径、截断标记和哈希。模型可见文本应提供可引用的稳定编号
  及标题/位置，由编号关联完整结构化出处；不必把整个哈希放入每段模型输入，但不能只保留 score 和正文。
- **阈值**：建议调用方请求契约使用 min_score=None 表示未指定；明确指定的 0 是阈值请求。
  文索未重排时拒绝非 None 阈值，不按融合分进行调用方侧补过滤，也不悄悄把 0 或正阈值丢弃。
  重排概率与调用方融合分属于不同分数，分别定义阈值对象，避免同一阈值重复应用于不同量纲。
- **授权**：调用方先按可信身份计算可访问集合，再与内容过滤取交集；模型或请求提供的标签不能扩大授权范围。
  未授权或授权集合为空时，在调用 SDK 前结束查询，不能传 doc_ids=()，因为它表示不限制。
  需要授权时，doc_id 列表只是调用方的内容选择手段，不使 SDK 成为鉴权系统；read/show 也必须重新检查权限。
  过滤范围查询使用 missing_scope='filtered'，向用户/模型展示状态时按权限处理全库 sync_status.issues 中的文件名和原因。
- **元数据**：不支持的 metadata 操作在接入层明确拒绝或声明该后端不可用于相应请求；不能先查 top-k 再过滤，
  也不能删除过滤条件继续执行。要求任意 metadata 查询的请求不能由现有过滤接口等价表达。
- **生命周期与并发**：资源创建方负责关闭；借用资源的插件不能擅自关闭。超时后的后台任务仍占用工作容量，
  停机先停止接收请求，再等待任务及关闭收尾。按实际 index_dir 协调严格查询，多个实例或进程可能共享同一把写锁。
  显式同步后并发 sync=False 查询是另一种契约；仅在调用方可控制写入窗口、接受同步点语义时采用，不能称为每请求严格同步。

接入回归至少覆盖：rank 与 score 顺序相反、多来源 ID 冲突、关闭应用诊断时的空结果状态、零授权文档、
未授权 read/show、非法 metadata、无重排时显式阈值、取消后关闭排空、同库严格查询锁冲突。
真实语义效果、目标规模性能与跨平台兼容性需另行验收，不能由接口测试推导。
