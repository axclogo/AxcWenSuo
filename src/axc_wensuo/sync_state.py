"""Persistent sync completeness and error context. 持久化同步完整性与异常上下文。"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from axc_wensuo.errors import SyncError, WenSuoRuntimeError
from axc_wensuo.models import SyncIssue, SyncStatus
from axc_wensuo.store import Store


def index_status(store: Store) -> SyncStatus:
	state = store.get_meta('sync_state')
	if state not in ('not_built', 'running_or_interrupted', 'complete'):
		raise WenSuoRuntimeError('索引同步状态缺失或损坏；请关闭实例后调用 KnowledgeBase.rebuild(root)')
	try:
		issues = [SyncIssue(**item) for item in json.loads(store.get_meta('sync_issues'))]
	except (ValueError, TypeError) as exc:
		raise WenSuoRuntimeError('索引同步问题记录损坏；请关闭实例后调用 KnowledgeBase.rebuild(root)') from exc
	issues.extend(SyncIssue(row['doc_id'], row['reason'], 'parse') for row in store.list_failures())
	return SyncStatus(state, state != 'complete' or bool(issues), issues)

def require_complete(status: SyncStatus) -> None:
	if status.incomplete:
		issues = status.issues or [SyncIssue(None, f'索引状态：{status.state}', 'completeness')]
		raise SyncError('completeness', issues)

@contextmanager
def sync_stage(stage: str, doc_id: str | None = None) -> Iterator[None]:
	"""Preserve the failing stage without suppressing errors. 保留失败阶段，不吞异常。"""
	try:
		yield
	except SyncError:
		raise
	except (OSError, sqlite3.Error, WenSuoRuntimeError) as exc:
		raise SyncError(stage, [SyncIssue(doc_id, str(exc), stage)]) from exc
