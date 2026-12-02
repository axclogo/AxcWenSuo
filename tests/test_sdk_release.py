"""Release regressions for SDK state and resource boundaries. SDK 状态与资源边界的发版回归。"""

from __future__ import annotations

import os
import sqlite3

import pytest
from helpers import make_embedder_dir, write, yaml_config

from axc_wensuo import ConfigError, SearchOptions, SyncError


def test_invalid_request_is_rejected_before_sync_or_model_loading(kb_factory):
	kb = kb_factory({'a.md': '# 标题\n\n内容。'}, config=yaml_config(dense={'enabled': True}))
	with pytest.raises(ConfigError, match='candidates'):
		kb.search('内容', options=SearchOptions(candidates=0))
	assert kb.sync_status().state == 'not_built'


def test_parse_failure_cache_identifies_attempted_bytes(kb_factory, monkeypatch):
	import axc_wensuo.parsers as parsers

	kb = kb_factory({'a.txt': b'\xff\xff'})
	original = parsers.decode_text

	def replace_during_parse(data, **kwargs):
		write(kb.root, 'a.txt', '修复后的内容。')
		return original(data, **kwargs)

	with monkeypatch.context() as patch:
		patch.setattr(parsers, 'decode_text', replace_during_parse)
		assert not kb.sync().complete
	assert kb.sync(strict=True).complete
	assert kb.search('修复').results


def test_sync_reloads_changed_model_even_when_stat_is_unchanged(kb_factory, tmp_path):
	models = tmp_path / 'models'
	model = make_embedder_dir(models / 'bge-small-zh-v1.5', ['鲸鱼', '# 标题\n\n鲸鱼。'])
	path = model / 'tokenizer.json'
	path.write_bytes(path.read_bytes() + b' ')
	kb = kb_factory({'a.md': '# 标题\n\n鲸鱼。'}, config=yaml_config(
		dense={'enabled': True}, models_dir=str(models)))
	kb.search('鲸鱼')
	previous = kb._embedder
	stat = path.stat()
	path.write_bytes(path.read_bytes()[:-1] + b'\n')
	os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
	assert kb.search('鲸鱼', options=SearchOptions(strict=True)).results
	assert kb._embedder is not previous
	assert kb._embedder.identity == kb.store.dense_signature()


def test_delete_error_includes_document(kb_factory, monkeypatch):
	kb = kb_factory({'a.md': '# 标题\n\n内容。'})
	kb.sync()
	(kb.root / 'a.md').unlink()

	def fail(doc_id):
		raise sqlite3.OperationalError('delete failed')

	monkeypatch.setattr(kb.store, 'delete_document', fail)
	with pytest.raises(SyncError) as caught:
		kb.sync(strict=True)
	assert caught.value.issues[0].doc_id == 'a.md'
	assert caught.value.stage == 'delete'


def test_invalid_onnx_is_a_structured_sync_error(kb_factory, tmp_path):
	models = tmp_path / 'models'
	model = make_embedder_dir(models / 'bge-small-zh-v1.5', ['内容'])
	(model / 'model.onnx').write_bytes(b'invalid model')
	kb = kb_factory({'a.md': '# 内容'}, config=yaml_config(dense={'enabled': True}, models_dir=str(models)))
	with pytest.raises(SyncError) as caught:
		kb.sync(strict=True)
	assert caught.value.stage == 'embedding'
	assert caught.value.issues[0].doc_id == 'a.md'
	assert caught.value.__cause__ is not None
