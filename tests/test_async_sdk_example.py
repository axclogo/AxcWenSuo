"""Exercise the host-owned async example. 验证宿主异步示例。"""

from __future__ import annotations

import asyncio
import importlib.util
import threading
from pathlib import Path

import pytest

from axc_wensuo import KnowledgeBase, SearchOptions

EXAMPLE = Path(__file__).resolve().parents[1] / 'examples' / 'async_sdk.py'
spec = importlib.util.spec_from_file_location('async_sdk', EXAMPLE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
AsyncSearch = module.AsyncSearch


def test_async_example_reuses_instance_in_own_thread(kb_factory, monkeypatch):
	root = kb_factory({'a.md': '# 主题\n\n鲸鱼。'}).root
	threads = []
	original_close = KnowledgeBase.close

	def close(kb):
		threads.append(threading.current_thread())
		return original_close(kb)

	async def scenario():
		async with AsyncSearch(root, max_pending=2) as host:
			results = await asyncio.gather(*(host.search('鲸鱼') for _ in range(4)))
			assert all(result.results for result in results)
			owner = host._kb._owner
			assert owner is not threading.current_thread()
		assert threads == [owner]
		await host.aclose()
		with pytest.raises(RuntimeError, match='已关闭'):
			await host.search('鲸鱼')

	with monkeypatch.context() as patch:
		patch.setattr(KnowledgeBase, 'close', close)
		asyncio.run(scenario())


def test_cancelled_submitted_work_continues_close_waits(kb_factory, monkeypatch):
	root = kb_factory({'a.md': '# 主题\n\n鲸鱼。'}).root
	started, release, completed = threading.Event(), threading.Event(), threading.Event()
	original = KnowledgeBase.search

	def slow(kb, *args, **kwargs):
		started.set()
		assert release.wait(5)
		result = original(kb, *args, **kwargs)
		completed.set()
		return result

	async def scenario():
		host = AsyncSearch(root, max_pending=1)
		query = asyncio.create_task(host.search('鲸鱼'))
		assert await asyncio.to_thread(started.wait, 5)
		queued = asyncio.create_task(host.search('尚未提交'))
		await asyncio.sleep(0)
		queued.cancel()
		with pytest.raises(asyncio.CancelledError):
			await queued
		query.cancel()
		with pytest.raises(asyncio.CancelledError):
			await query
		closing = asyncio.create_task(host.aclose())
		await asyncio.sleep(0)
		assert not closing.done() and not completed.is_set()
		closing.cancel()
		with pytest.raises(asyncio.CancelledError):
			await closing
		release.set()
		await host.aclose()
		assert completed.is_set() and host._kb._closed

	monkeypatch.setattr(KnowledgeBase, 'search', slow)
	try:
		asyncio.run(scenario())
	finally:
		release.set()


def test_cancelled_query_failure_is_observed_at_close(kb_factory, monkeypatch):
	root = kb_factory({'a.md': '# 主题\n\n鲸鱼。'}).root
	started, release = threading.Event(), threading.Event()

	def fail(kb, *args, **kwargs):
		started.set()
		assert release.wait(5)
		raise ValueError('background failure')

	async def scenario():
		host = AsyncSearch(root)
		task = asyncio.create_task(host.search('鲸鱼', options=SearchOptions(strict=True)))
		assert await asyncio.to_thread(started.wait, 5)
		task.cancel()
		with pytest.raises(asyncio.CancelledError):
			await task
		release.set()
		with pytest.raises(ExceptionGroup) as caught:
			await host.aclose()
		assert str(caught.value.exceptions[0]) == 'background failure'
		assert host._kb._closed

	monkeypatch.setattr(KnowledgeBase, 'search', fail)
	try:
		asyncio.run(scenario())
	finally:
		release.set()


def test_cancelled_success_does_not_retain_response(kb_factory, monkeypatch):
	root = kb_factory({'a.md': '# 标题\n\n鲸鱼。'}).root
	started, release = threading.Event(), threading.Event()
	original = KnowledgeBase.search

	def slow(kb, *args, **kwargs):
		started.set()
		assert release.wait(5)
		return original(kb, *args, **kwargs)

	async def scenario():
		async with AsyncSearch(root) as host:
			task = asyncio.create_task(host.search('鲸鱼'))
			assert await asyncio.to_thread(started.wait, 5)
			task.cancel()
			with pytest.raises(asyncio.CancelledError):
				await task
			release.set()
			await host.search('鲸鱼')
			assert not host._detached

	monkeypatch.setattr(KnowledgeBase, 'search', slow)
	try:
		asyncio.run(scenario())
	finally:
		release.set()
