"""Docling adapter unit tests. Docling 适配层单元测试。"""

from __future__ import annotations

import pytest

from axc_wensuo.chunker import chunk_document
from axc_wensuo.parsers.docling import _build

doc = pytest.importorskip('docling_core.types.doc')

def _prov(*pages: int):
	return [doc.ProvenanceItem(page_no=page, charspan=(0, 0),
		bbox=doc.BoundingBox(l=0, t=0, r=2, b=3, coord_origin='TOPLEFT')) for page in pages]

def _text(value: str, label: str = 'text', pages=(1,)):
	return doc.TextItem(self_ref='#/texts/0', orig=value, text=value, label=label, prov=_prov(*pages))

def _heading(value: str, pages=(1,)):
	return doc.SectionHeaderItem(self_ref='#/texts/0', orig=value, text=value, level=1, prov=_prov(*pages))

def _table(rows: list[list[str]], pages=(2,)):
	cells = [doc.TableCell(text=value, start_row_offset_idx=r, end_row_offset_idx=r + 1,
		start_col_offset_idx=c, end_col_offset_idx=c + 1) for r, row in enumerate(rows) for c, value in enumerate(row)]
	data = doc.TableData(num_rows=len(rows), num_cols=len(rows[0]), table_cells=cells)
	return doc.TableItem(self_ref='#/tables/0', prov=_prov(*pages), data=data)

class _FakeDocument:
	def __init__(self, items):
		self._items = items

	def iterate_items(self, with_groups: bool = False):
		return iter(self._items)

def test_pdf_page_locations():
	document = _FakeDocument(
		[
			(_heading('巡检报告', pages=(1,)), 0),
			(_text('第一页内容。', pages=(1,)), 1),
			(_table([['项目', '状态'], ['磁盘', '正常']], pages=(2,)), 1),
			(_text('结论。', pages=(3,)), 1),
		]
	)
	parsed = _build('a.pdf', '.pdf', document)
	assert parsed.blocks[0].kind == 'heading'
	assert parsed.blocks[2].location.kind == 'page'
	assert parsed.blocks[2].location.start == 2
	chunks = chunk_document(parsed, scope='_root', doc_title=parsed.doc_title)
	assert any(chunk.location.kind == 'page' for chunk in chunks)

def test_xlsx_sheet_and_rows():
	sheet_group = doc.GroupItem(self_ref='#/groups/0', label='sheet', name='成本')
	document = _FakeDocument(
		[
			(sheet_group, 0),
			(_table([['科目', '金额'], ['人力', '5000'], ['设备', '2000']]), 1),
		]
	)
	parsed = _build('a.xlsx', '.xlsx', document)
	table_block = next(block for block in parsed.blocks if block.kind == 'table')
	assert table_block.location.kind == 'sheet'
	assert table_block.location.sheet == '成本'
	assert table_block.location.row_start == 2
	chunks = chunk_document(parsed, scope='_root', doc_title=parsed.doc_title)
	chunk = next(chunk for chunk in chunks if chunk.is_table)
	assert chunk.location.kind == 'sheet'
	assert chunk.location.sheet == '成本'
	assert chunk.location.row_start == 2
	assert chunk.location.row_end == 3

def test_pptx_slide_and_docx_section():
	pptx = _FakeDocument(
		[
			(_heading('第一页', pages=(1,)), 0),
			(_text('幻灯片内容。', pages=(1,)), 1),
		]
	)
	parsed = _build('a.pptx', '.pptx', pptx)
	assert all(block.location.kind == 'slide' for block in parsed.blocks)

	docx = _FakeDocument(
		[
			(_heading('年度总结', pages=(1,)), 0),
			(_text('正文。', pages=(1,)), 1),
		]
	)
	parsed = _build('a.docx', '.docx', docx)
	assert parsed.blocks[0].location.kind == 'section'
	chunks = chunk_document(parsed, scope='_root', doc_title=parsed.doc_title)
	assert chunks[0].location.kind == 'section'

def test_missing_sheet_provenance_has_no_invented_rows():
	table = _table([['项目', '值'], ['鲸鱼', '一']])
	table.prov = []
	group = doc.GroupItem(self_ref='#/groups/0', label='sheet', name='成本')
	parsed = _build('a.xlsx', '.xlsx', _FakeDocument([(group, 0), (table, 1)]))
	assert parsed.blocks[0].location.to_dict() == {'kind': 'section'}
