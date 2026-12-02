"""Host-owned async integration, not a library API. 宿主维护的异步示例，不属于库 API。"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from axc_wensuo import KnowledgeBase, SearchOptions
from axc_wensuo.models import SearchResult


class AsyncSearch:
	"""One worker owns one instance for its whole lifetime. 单个工作线程持有实例的整个生命周期。"""

	def __init__(self, root: str | Path, *, max_pending: int = 8) -> None:
		if type(max_pending) is not int or max_pending <= 0:
			raise ValueError('max_pending 必须是正整数')
		self._loop = asyncio.get_running_loop()
		self._root = root
		self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='wensuo')
		self._slots = asyncio.Semaphore(max_pending)
		self._kb: KnowledgeBase | None = None
		self._closed = False
		self._closing: asyncio.Task | None = None
		self._detached: set[asyncio.Future] = set()
		self._background_errors: list[BaseException] = []

	def _check_loop(self) -> None:
		if asyncio.get_running_loop() is not self._loop:
			raise RuntimeError('AsyncSearch 必须在创建它的事件循环中调用')

	def _search(self, query: str, top_k: int, options: SearchOptions | None) -> SearchResult:
		if self._kb is None:
			self._kb = KnowledgeBase(self._root)
		return self._kb.search(query, top_k=top_k, options=options)

	async def search(self, query: str, *, top_k: int = 5, options: SearchOptions | None = None) -> SearchResult:
		self._check_loop()
		if self._closed:
			raise RuntimeError('AsyncSearch 已关闭')
		await self._slots.acquire()
		if self._closed:
			self._slots.release()
			raise RuntimeError('AsyncSearch 已关闭')
		future = asyncio.wrap_future(self._executor.submit(self._search, query, top_k, options))
		future.add_done_callback(lambda _done: self._slots.release())
		try:
			return await asyncio.shield(future)
		except asyncio.CancelledError:
			# Submitted work continues; close observes its failure. 已提交工作继续，关闭时检查其失败。
			self._detached.add(future)
			future.add_done_callback(self._observe_detached)
			raise

	def _observe_detached(self, future: asyncio.Future) -> None:
		self._detached.remove(future)
		error = future.exception()
		if error is not None:
			self._background_errors.append(error)

	def _close(self) -> None:
		if self._kb is not None:
			self._kb.close()

	async def _shutdown(self) -> None:
		try:
			outcomes = await asyncio.gather(
				asyncio.wrap_future(self._executor.submit(self._close)), return_exceptions=True
			)
		finally:
			await asyncio.to_thread(self._executor.shutdown, wait=True)
		await asyncio.gather(*self._detached, return_exceptions=True)
		errors = self._background_errors + [item for item in outcomes if isinstance(item, BaseException)]
		self._background_errors.clear()
		if errors:
			raise BaseExceptionGroup('后台查询或关闭失败', errors)

	async def aclose(self) -> None:
		self._check_loop()
		if self._closing is None:
			self._closed = True
			self._closing = asyncio.create_task(self._shutdown())
		await asyncio.shield(self._closing)

	async def __aenter__(self) -> AsyncSearch:
		self._check_loop()
		if self._closed:
			raise RuntimeError('AsyncSearch 已关闭')
		return self

	async def __aexit__(self, *exc_info: object) -> None:
		await self.aclose()
