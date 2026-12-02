"""Exception types and exit codes. 异常类型与退出码。"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from axc_wensuo.models import SyncIssue


class WenSuoError(Exception):
	"""Base exception. 异常基类。"""

	code: int = 3

	def __init__(self, message: str) -> None:
		super().__init__(message)
		self.message = message

class ConfigError(WenSuoError):
	"""Configuration error, exit 2. 配置错误，退出码 2。"""

	code = 2

class WenSuoRuntimeError(WenSuoError):
	"""Runtime error, exit 3. 运行错误，退出码 3。"""

	code = 3

class SyncError(WenSuoRuntimeError):
	"""Sync failure may follow committed changes. 同步失败之前可能已有提交。"""

	def __init__(self, stage: str, issues: list[SyncIssue], *, may_have_changes: bool = True) -> None:
		self.stage = stage
		self.issues = issues
		self.may_have_changes = may_have_changes
		details = '; '.join(f'{item.doc_id or "知识库"}: {item.reason}' for item in issues)
		super().__init__(f'同步失败 [{stage}]：{details}；可能已提交修改：{may_have_changes}')

	def to_dict(self) -> dict:
		return {
			'stage': self.stage,
			'issues': [item.to_dict() for item in self.issues],
			'may_have_changes': self.may_have_changes,
		}

@contextmanager
def onnx_errors() -> Iterator[None]:
	"""Translate native runtime errors without catching programming errors. 转换原生运行异常，不吞编程错误。"""
	from onnxruntime.capi.onnxruntime_pybind11_state import (
		EPFail,
		Fail,
		InvalidArgument,
		InvalidGraph,
		InvalidProtobuf,
		NoSuchFile,
		RuntimeException,
	)
	from onnxruntime.capi.onnxruntime_pybind11_state import NotImplemented as OrtNotImplemented

	try:
		yield
	except (EPFail, Fail, InvalidArgument, InvalidGraph, InvalidProtobuf, NoSuchFile, RuntimeException,
		OrtNotImplemented) as exc:
		raise WenSuoRuntimeError(f'ONNX 运行失败：{exc}') from exc
