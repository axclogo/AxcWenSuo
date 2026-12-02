"""Query filters and SQL fragments. 检索过滤条件与 SQL 片段。"""

from __future__ import annotations

import datetime as dt
import json
import unicodedata
from dataclasses import dataclass, replace
from typing import Any

from axc_wensuo.errors import ConfigError


def _dedupe(values: tuple[str, ...]) -> tuple[str, ...]:
	seen: set[str] = set()
	result: list[str] = []
	for value in values:
		if value not in seen:
			seen.add(value)
			result.append(value)
	return tuple(result)

def normalize_file_types(values: tuple[str, ...]) -> tuple[str, ...]:
	"""Normalize extensions to lowercase without dot. 扩展名统一为小写无点。"""
	result: list[str] = []
	for value in values:
		item = value.strip().lower()
		if item.startswith('.'):
			item = item[1:]
		if not item:
			raise ConfigError('file_types 不能包含空扩展名')
		result.append(item)
	return _dedupe(tuple(result))

@dataclass(frozen=True)
class Filters:
	"""AND-combined query filters. “与”关系的过滤条件。"""

	scope: tuple[str, ...] = ()
	path_prefix: str | None = None
	tags: tuple[str, ...] = ()
	file_types: tuple[str, ...] = ()
	modified_after: dt.date | None = None
	doc_ids: tuple[str, ...] = ()
	tags_any: tuple[str, ...] = ()

	def __post_init__(self) -> None:
		for name in ('scope', 'tags', 'file_types', 'doc_ids', 'tags_any'):
			values = getattr(self, name)
			if not isinstance(values, (tuple, list)) or any(
				not isinstance(value, str) or not value for value in values
			):
				raise ConfigError(f'{name} 必须是非空字符串的列表或元组，空集合表示不限制')
		if self.path_prefix is not None and not isinstance(self.path_prefix, str):
			raise ConfigError('path_prefix 必须是字符串')
		if self.modified_after is not None and not isinstance(self.modified_after, dt.date):
			raise ConfigError('modified_after 必须是 date')

	def normalized(self) -> Filters:
		return replace(
			self,
			scope=_dedupe(tuple(_nfc(scope) for scope in self.scope if scope)),
			tags=_dedupe(tuple(_nfc(tag) for tag in self.tags if tag)),
			doc_ids=_dedupe(tuple(_nfc(value) for value in self.doc_ids)),
			tags_any=_dedupe(tuple(_nfc(value) for value in self.tags_any)),
			file_types=normalize_file_types(self.file_types),
			path_prefix=_nfc(self.path_prefix) if self.path_prefix else None,
		)

	def is_empty(self) -> bool:
		return not self.to_dict()

	def to_dict(self) -> dict[str, Any]:
		"""Canonical dict for gap dedupe. 用于缺口去重的规范字典。"""
		data: dict[str, Any] = {}
		if self.file_types:
			data['file_types'] = list(self.file_types)
		if self.modified_after is not None:
			data['modified_after'] = self.modified_after.isoformat()
		if self.path_prefix:
			data['path_prefix'] = self.path_prefix
		if self.scope:
			data['scope'] = list(self.scope)
		if self.tags:
			data['tags'] = list(self.tags)
		if self.doc_ids:
			data['doc_ids'] = list(self.doc_ids)
		if self.tags_any:
			data['tags_any'] = list(self.tags_any)
		return data

	def canonical_json(self) -> str:
		return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True, separators=(',', ':'))

	def where(self, alias: str) -> tuple[str, list[Any]]:
		"""Build SQL conditions for an alias. 生成别名对应的 SQL 条件。"""
		conditions: list[str] = []
		params: list[Any] = []
		if self.scope:
			placeholders = ', '.join('?' for _ in self.scope)
			conditions.append(f'{alias}.scope IN ({placeholders})')
			params.extend(self.scope)
		if self.path_prefix:
			conditions.append(f'substr({alias}.doc_id, 1, ?) = ?')
			params.extend([len(self.path_prefix), self.path_prefix])
		for tag in self.tags:
			conditions.append(f'EXISTS (SELECT 1 FROM doc_tags AS t WHERE t.doc_id = {alias}.doc_id AND t.tag = ?)')
			params.append(tag)
		if self.file_types:
			parts = [f"lower({alias}.doc_id) LIKE ? ESCAPE '\\'" for _ in self.file_types]
			conditions.append('(' + ' OR '.join(parts) + ')')
			params.extend(f'%.{_escape_like(value)}' for value in self.file_types)
		if self.doc_ids:
			conditions.append(f'{alias}.doc_id IN ({", ".join("?" for _ in self.doc_ids)})')
			params.extend(self.doc_ids)
		if self.tags_any:
			placeholders = ', '.join('?' for _ in self.tags_any)
			conditions.append(
				f'EXISTS (SELECT 1 FROM doc_tags t WHERE t.doc_id = {alias}.doc_id AND t.tag IN ({placeholders}))'
			)
			params.extend(self.tags_any)
		if self.modified_after is not None:
			conditions.append(f'{alias}.modified_ts >= ?')
			params.append(local_midnight(self.modified_after))
		return ' AND '.join(conditions), params

def _nfc(value: str) -> str:
	return unicodedata.normalize('NFC', value)

def _escape_like(value: str) -> str:
	return value.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')

def local_midnight(day: dt.date) -> float:
	"""Local midnight timestamp. 本地时区当日 00:00。"""
	return dt.datetime.combine(day, dt.time.min).timestamp()

def parse_modified_after(value: str) -> dt.date:
	try:
		return dt.date.fromisoformat(value)
	except ValueError as exc:
		raise ConfigError(f'--modified-after 必须是 YYYY-MM-DD 格式：{value!r}') from exc
