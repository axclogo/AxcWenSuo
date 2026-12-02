# 使用指南

本文讲怎么装、怎么用、怎么配。行为细节以 [REQUIREMENTS.md](REQUIREMENTS.md) 为准；实现原理见
[ARCHITECTURE.md](ARCHITECTURE.md)。

## 1. 安装

需要 Python 3.11 ~ 3.13，推荐用 [uv](https://docs.astral.sh/uv/)。

```bash
uv add axc-wensuo              # 核心：Markdown、TXT、CSV/TSV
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

收纳的扩展名：`.md`、`.markdown`、`.txt`、`.csv`、`.tsv`；装了 `docs` 扩展再加 `.pdf`、`.docx`、`.pptx`、
`.xlsx`、`.html`、`.htm`。总是跳过：以 `.` 开头的文件和目录、`node_modules/`、`__pycache__/`、超过 `max_file_mb`
的文件。文件符号链接会跟随，目录符号链接不跟随。

## 4. 命令行

```bash
cd ~/Documents/notes                  # 不给 --root 时用当前目录
ws search "用户表的 user_id 字段"
ws search "部署 环境变量" --top-k 10 --scope 运维 --format json
ws read "数据字典/用户.md" --section "用户表 > 字段说明"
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
	result = kb.search('用户表的 user_id 字段', top_k=5, scope=['数据字典'])
	for hit in result.results:
		print(hit.rank, hit.doc_id, hit.title_path, hit.location.to_dict(), hit.text[:100])
	print(result.missing_identifiers)              # 查询里在知识库中不存在的标识符

	filtered = kb.search('部署', options=SearchOptions(
		filters=Filters(tags=('运维',), file_types=('md',), path_prefix='手册/'),
		max_chars=400,
		expand_section=True,
	))
	doc = kb.read('数据字典/用户.md', section='用户表 > 字段说明', options=ReadOptions(max_chars=5000))
	chunk = kb.show(result.results[0].chunk_id)
	docs = kb.list_docs(scope=['数据字典'])
	print(result.to_dict())                         # 与命令行 --format json 完全相同
```

- 返回对象都是 dataclass，`to_dict()` 的结构与命令行 JSON 一致。
- **一个实例只在一个线程里用**。Web 服务请按请求或按线程各开一个实例；多个实例、多个进程同时用同一个知识库是安全的。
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
scopes: {}                  # 专题描述，例如 {数据字典: 表结构与字段说明}
scope_rules: []             # 例如 [{glob: "**/*报销*", scope: 财务}]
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
- [报销, 费用报销]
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

- 默认（不重排）：`score_kind` 为 `rank_only`，分数只能比较先后，不能当阈值，传 `--min-score` 会报参数错误。
- 配置 `rerank.model_dir` 后开启重排：`score_kind` 为 `calibrated`，分数是校准概率，`--min-score` 过滤掉低于阈值的结果，
  全部低于阈值时返回空（退出码 1）。模型目录要有 `model.onnx`、`tokenizer.json`、`model_meta.json`，规格见需求文档第 7.4 节；
  `model_meta.json` 没有 `default_min_score` 时，阈值须由 `rerank.min_score` 或 `--min-score` 给出。
- `missing_identifiers`：查询里的英文标识符（如 `user_id`、`v2.1`）在知识库所有段里都没出现过，说明知识库缺这块内容，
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

- 同步期间搜索照常可用：拿不到写锁时用已有索引查询，结果带 `stale: true`。
- 一次上传大量文档时，先在后台跑完 `kb.sync()` 或 `ws sync`，再开放搜索。

### 9.2 给 AI agent 用

文档放到固定目录，agent 通过命令行调用：

```bash
ws --root /data/kb search "接口超时怎么排查" --top-k 5 --format json
ws --root /data/kb read "运维/接口.md" --section "接口 > 超时" --format json
```

每次调用都会自动增量同步。需要 MCP 的客户端，可以用 Python API 自己包一层。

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

单线程实测（约 3,000 段中文技术文档）：查询 p95 约 18 ms；命令行冷启动 0.3 ~ 0.5 s；首次建索引约 110 秒；
改一个文件后同步约 0.1 秒；1 万个文件无变化时同步约 150 ms。规模上限约 10 万段（向量为暴力点积）。
`--threads N` 或配置 `threads` 可以加快首次建索引。

## 12. 常见问题

| 现象 | 处理 |
| --- | --- |
| `向量模型未就绪` | 执行 `ws models download`，或配置 `models_dir`，或写 `dense: {enabled: false}` |
| PDF、Office 文件出现在 `doctor` 的跳过列表 | 安装 `axc-wensuo[docs]` |
| 某个文件出现在 `doctor` 的失败列表 | 看失败原因（编码、权限、CSV 格式）；修好文件后下次同步会自动重试 |
| `索引版本不兼容` | 删除索引目录（默认 `<根目录>/.wensuo/`）后重新同步 |
| 结果带 `stale: true` | 另一个进程正在同步，本次用的是已有索引；稍后再查即可 |
| 搜不到但确定有 | 看 `missing_identifiers` 和 `ws gaps`；加同义词，或用 `--expand-section` 看完整章节 |
