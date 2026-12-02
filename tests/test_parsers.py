from __future__ import annotations

import pytest

from axc_wensuo.errors import WenSuoRuntimeError
from axc_wensuo.parsers import find_section, parse_file, parse_markdown, parse_table, parse_text
from axc_wensuo.parsers.base import ParseError, render_table
from axc_wensuo.parsers.text import decode_text

MARKDOWN = """---
title: 自定义标题
tags: [alpha, beta]
aliases: deploy-guide
scope: 运维
---

# 一级标题

开头内容。

## 二级标题

段落一。

```python
# 代码块里的井号不是标题
print('x')
```

| 字段 | 说明 |
| --- | --- |
| user_id | 主键 |

### 三级标题

- 列表项一
- 列表项二

## 另一个二级标题

结尾。
"""


def test_markdown_front_matter_and_blocks():
	doc = parse_markdown('doc.md', MARKDOWN)
	assert doc.doc_title == '自定义标题'
	assert doc.tags == ['alpha', 'beta']
	assert doc.aliases == ['deploy-guide']
	assert doc.scope_hint == '运维'
	headings = [(block.level, block.label) for block in doc.blocks if block.kind == 'heading']
	assert headings == [(1, '一级标题'), (2, '二级标题'), (3, '三级标题'), (2, '另一个二级标题')]
	code = next(block for block in doc.blocks if block.kind == 'code')
	assert '# 代码块里的井号不是标题' in code.text
	assert code.line_start == 16
	table = next(block for block in doc.blocks if block.kind == 'table')
	assert table.table.rows == [['字段', '说明'], ['user_id', '主键']]
	assert table.table.row_lines == [21, 23]
	assert [block.kind for block in doc.blocks if block.kind == 'list'] == ['list', 'list']

def test_markdown_title_fallbacks():
	doc = parse_markdown('纪要.md', '# 会议纪要\n\n内容\n')
	assert doc.doc_title == '会议纪要'
	doc = parse_markdown('无标题文件.txt', '正文\n')
	assert doc.doc_title == '无标题文件'

def test_markdown_leading_heading_less_content():
	doc = parse_markdown('a.md', '前言段落\n\n# 标题\n\n正文\n')
	assert doc.blocks[0].kind == 'paragraph'
	assert doc.blocks[0].text == '前言段落'

def test_broken_front_matter_is_parse_failure():
	with pytest.raises(ParseError, match='YAML'):
		parse_markdown('a.md', '---\ntitle: [\n---\n\n正文\n')

def test_find_section():
	doc = parse_markdown('a.md', MARKDOWN)
	found = find_section(doc, ['一级标题', '二级标题'])
	assert found is not None
	start, end = found
	slice_text = doc.text[start:end]
	assert slice_text.startswith('## 二级标题')
	assert '### 三级标题' in slice_text
	assert '另一个二级标题' not in slice_text
	assert find_section(doc, ['一级标题', '不存在']) is None
	assert find_section(doc, ['二级标题']) is None
	assert find_section(doc, []) is None

def test_render_table_escapes():
	text = render_table([['a|b', 'x\ny'], ['c', 'd']])
	assert '| a\\|b | x y |' in text
	assert '| --- | --- |' in text

def test_text_paragraphs():
	doc = parse_text('a.txt', '第一段\n继续\n\n第二段\n')
	assert [block.text for block in doc.blocks] == ['第一段\n继续', '第二段']
	assert doc.blocks[0].line_start == 1
	assert doc.blocks[1].line_start == 4

def test_decode_gb18030():
	raw = '中文笔记'.encode('gb18030')
	text, encoding = decode_text(raw)
	assert text == '中文笔记'
	assert encoding == 'gb18030'

def test_decode_invalid():
	with pytest.raises(ParseError):
		decode_text(b'\xff\xff')

def test_csv_table():
	doc = parse_table('a.csv', '工号,姓名\nE001,张三\nE002,李四\n')
	assert doc.doc_title == 'a'
	assert len(doc.blocks) == 1
	table = doc.blocks[0].table
	assert table.rows[0] == ['工号', '姓名']
	assert table.row_lines == [1, 2, 3]
	assert '| E002 | 李四 |' in doc.text

def test_empty_csv():
	doc = parse_table('a.csv', '\n\n')
	assert doc.blocks == []
	assert doc.empty

def test_parse_file_dispatch_and_missing_docs(tmp_path):
	md = tmp_path / 'a.md'
	md.write_text('# 标题\n\n正文\n', encoding='utf-8', newline='')
	assert parse_file(md, 'a.md').doc_title == '标题'
	txt = tmp_path / 'a.txt'
	txt.write_bytes('中文'.encode('gb18030'))
	assert parse_file(txt, 'a.txt').text == '中文'
	unknown = tmp_path / 'a.xyz'
	unknown.write_text('x', encoding='utf-8')
	with pytest.raises(ParseError):
		parse_file(unknown, 'a.xyz')
	pdf = tmp_path / 'a.pdf'
	pdf.write_bytes(b'%PDF-1.4\n')
	if not __import__('axc_wensuo.parsers', fromlist=['docs_extra_available']).docs_extra_available():
		with pytest.raises(WenSuoRuntimeError, match='docs'):
			parse_file(pdf, 'a.pdf', index_dir=tmp_path / 'idx')

def test_unknown_front_matter_fields_ignored():
	doc = parse_markdown('a.md', '---\ntitle: T\nunknown: 1\n---\n\n正文\n')
	assert doc.doc_title == 'T'
	assert 'unknown' not in doc.meta

def test_parsed_cache_paths(tmp_path):
	from axc_wensuo.parsers.docling import parsed_cache_path, remove_parsed_cache

	path = parsed_cache_path(tmp_path, 'abc123', '2.5.0')
	assert path == tmp_path / 'parsed' / 'abc123-2.5.0.json'
	path.parent.mkdir(parents=True, exist_ok=True)
	path.write_text('{}', encoding='utf-8')
	assert remove_parsed_cache(tmp_path, 'abc123', 'docling:2.5.0') is True
	assert not path.exists()
	assert remove_parsed_cache(tmp_path, 'abc123', 'docling:2.5.0') is False
	assert remove_parsed_cache(tmp_path, 'abc123', 'markdown:1') is False


def test_single_column_pipe_table():
	doc = parse_markdown('a.md', '# 表\n\n| 名称 |\n| --- |\n| 甲 |\n| 乙 |\n')
	table = next(block for block in doc.blocks if block.kind == 'table')
	assert table.table.rows == [['名称'], ['甲'], ['乙']]
	assert table.line_start == 3


def test_thematic_break_is_not_a_paragraph():
	doc = parse_markdown('a.md', '# 标题\n\n正文\n---\n\n***\n')
	assert [block.kind for block in doc.blocks] == ['heading', 'paragraph', 'rule', 'rule']


def test_heading_trailing_hash_kept_and_section_found():
	text = '# 语言\n\n## C#\n\nC# 内容。\n\n## F# ##\n\nF# 内容。\n\n## 结尾 #\n\n完。\n'
	doc = parse_markdown('a.md', text)
	headings = [block.label for block in doc.blocks if block.kind == 'heading']
	assert headings == ['语言', 'C#', 'F#', '结尾']
	start, end = find_section(doc, ['语言', 'C#'])
	assert doc.text[start:end].startswith('## C#\n\nC# 内容。')


def test_multiline_csv_record_starts_at_first_line():
	doc = parse_table('a.csv', 'a,b\n1,"第一行\n第二行"\n2,z\n')
	table = doc.blocks[0].table
	assert table.row_lines == [1, 2, 4]
	assert table.row_end_lines == [1, 3, 4]
	from axc_wensuo.chunker import chunk_document

	chunks = chunk_document(doc, scope='_root', doc_title='a', max_chars=1200, min_chars=1)
	assert chunks[0].location.start == 2
	assert chunks[0].location.end == 4


def test_docx_heading_level_comes_from_item_level():
	from axc_wensuo.parsers.docling import _build

	doc = pytest.importorskip('docling_core.types.doc')

	def heading(text: str, level: int):
		return doc.SectionHeaderItem(self_ref='#/texts/0', text=text, orig=text, level=level, prov=[])

	def paragraph(text: str):
		return doc.TextItem(self_ref='#/texts/0', text=text, orig=text, label='text', prov=[])

	class FakeDocument:
		def iterate_items(self, with_groups: bool = False):
			# Tree depth (second value) is deeper than the heading level. 树深度大于标题级别。
			return iter([(heading('年度总结', 1), 2), (paragraph('正文。'), 3), (heading('目标', 2), 3)])

	parsed = _build('报告.docx', '.docx', FakeDocument())
	assert [block.level for block in parsed.blocks if block.kind == 'heading'] == [1, 2]
	assert parsed.doc_title == '年度总结'
