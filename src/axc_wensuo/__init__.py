"""AxcWenSuo: offline, Chinese-first RAG engine. 文索：中文优先、离线本地 RAG 引擎。"""

from __future__ import annotations

from axc_wensuo.errors import ConfigError, SyncError, WenSuoError, WenSuoRuntimeError
from axc_wensuo.filters import Filters
from axc_wensuo.kb import KnowledgeBase, ListDocsOptions, ReadOptions, SearchOptions
from axc_wensuo.models import SyncIssue, SyncStatus

__version__ = '0.3.0'

__all__ = [
	'ConfigError',
	'Filters',
	'KnowledgeBase',
	'ListDocsOptions',
	'ReadOptions',
	'SearchOptions',
	'SyncError',
	'SyncStatus',
	'SyncIssue',
	'WenSuoError',
	'WenSuoRuntimeError',
	'__version__',
]
