"""Parser registry and file entry. 解析器注册与文件入口。"""

from __future__ import annotations

import hashlib
from pathlib import Path

from axc_wensuo.parsers.base import (
	Block,
	ParsedDocument,
	ParseError,
	Table,
	clean_heading,
	document_title,
	find_section,
	heading_title,
	normalize_meta_list,
	render_table,
)
from axc_wensuo.parsers.docling import DoclingParser, docling_available, remove_parsed_cache
from axc_wensuo.parsers.markdown import PARSER_VERSION as MARKDOWN_VERSION
from axc_wensuo.parsers.markdown import parse_markdown
from axc_wensuo.parsers.table import parse_table
from axc_wensuo.parsers.text import decode_text, parse_text

TEXT_EXTENSIONS = frozenset({'.txt', '.py', '.js', '.ts', '.json', '.yaml', '.yml', '.toml', '.rst'})
CORE_EXTENSIONS = frozenset({'.md', '.markdown', '.csv', '.tsv'}) | TEXT_EXTENSIONS
DOCS_EXTENSIONS = frozenset({'.pdf', '.docx', '.pptx', '.xlsx', '.html', '.htm'})
SUPPORTED_EXTENSIONS = CORE_EXTENSIONS | DOCS_EXTENSIONS

_MD_EXTS = frozenset({'.md', '.markdown'})
_TABLE_EXTS = {'.csv': ',', '.tsv': '\t'}


def docs_extra_available() -> bool:
	return docling_available()

def parser_version_for(extension: str) -> str:
	suffix = extension.lower()
	if suffix in _MD_EXTS:
		return f'markdown:{MARKDOWN_VERSION}'
	if suffix in TEXT_EXTENSIONS:
		return 'text:1'
	if suffix in _TABLE_EXTS:
		return 'table:1'
	if suffix in DOCS_EXTENSIONS:
		from axc_wensuo.parsers import docling as docling_parser

		return docling_parser.parser_version()
	raise ParseError(f'不支持的扩展名：{suffix}')

def parse_file(
	path: str | Path, doc_id: str, *, index_dir: str | Path | None = None, docling: DoclingParser | None = None
) -> ParsedDocument:
	file_path = Path(path)
	try:
		data = file_path.read_bytes()
	except OSError as exc:
		raise ParseError(f'无法读取文件：{exc}') from exc
	digest = hashlib.sha256(data).hexdigest()
	try:
		parsed = _parse_content(file_path, doc_id, data, index_dir, docling)
	except ParseError as exc:
		raise ParseError(str(exc), source_sha256=digest) from exc
	parsed.source_sha256 = digest
	return parsed

def _parse_content(
	path: Path, doc_id: str, data: bytes, index_dir: str | Path | None, docling: DoclingParser | None
) -> ParsedDocument:
	suffix = path.suffix.lower()
	if suffix in DOCS_EXTENSIONS:
		if index_dir is None:
			raise ParseError('解析该格式需要索引目录（用于解析缓存）')
		parser = docling if docling is not None else DoclingParser()
		return parser.parse(doc_id, path, Path(index_dir), source_sha256=hashlib.sha256(data).hexdigest())
	text, _encoding = decode_text(data, path=str(path))
	if suffix in _MD_EXTS:
		return parse_markdown(doc_id, text)
	if suffix in TEXT_EXTENSIONS:
		return parse_text(doc_id, text)
	if suffix in _TABLE_EXTS:
		return parse_table(doc_id, text, delimiter=_TABLE_EXTS[suffix])
	raise ParseError(f'不支持的扩展名：{suffix}')


__all__ = [
	'Block',
	'CORE_EXTENSIONS',
	'DOCS_EXTENSIONS',
	'SUPPORTED_EXTENSIONS',
	'ParsedDocument',
	'ParseError',
	'Table',
	'clean_heading',
	'decode_text',
	'docs_extra_available',
	'document_title',
	'find_section',
	'heading_title',
	'normalize_meta_list',
	'parse_file',
	'remove_parsed_cache',
	'parser_version_for',
	'render_table',
]
