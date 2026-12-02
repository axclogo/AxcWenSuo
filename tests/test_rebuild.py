"""Public full rebuild and maintenance boundaries. 公开全量重建及维护边界。"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from helpers import make_embedder_dir, write, yaml_config

from axc_wensuo import ConfigError, KnowledgeBase, SearchOptions, SyncError
from axc_wensuo.config import load_config
from axc_wensuo.store import IndexLock

NO_WRITE = SearchOptions(sync=False, record_gaps=False)


def test_rebuild_reprocesses_all_sources_and_clears_derived_data(kb_factory):
	kb = kb_factory({'a.md': '鲸鱼', 'gone.md': '海豚'})
	kb.sync()
	kb.search('missing_identifier')
	root, index_dir = kb.root, kb.config.index_dir
	cache = index_dir / 'parsed'
	cache.mkdir()
	(cache / 'obsolete.json').write_text('broken', encoding='utf-8')
	(index_dir / 'host-owned.txt').write_text('keep', encoding='utf-8')
	kb.close()
	stat = (root / 'a.md').stat()
	write(root, 'a.md', '海豹')
	os.utime(root / 'a.md', ns=(stat.st_atime_ns, stat.st_mtime_ns))
	(root / 'gone.md').unlink()
	report = KnowledgeBase.rebuild(root)
	assert report.complete and report.added == ['a.md']
	assert not cache.exists()
	assert (index_dir / 'host-owned.txt').read_text() == 'keep'
	assert (root / 'wensuo.yaml').is_file()
	with KnowledgeBase(root) as reopened:
		assert reopened.search('海豹', options=NO_WRITE).results
		assert not reopened.search('鲸鱼', options=NO_WRITE).results
		assert reopened.gaps().gaps == []
		assert not reopened.sync_status().incomplete

def test_rebuild_accepts_incompatible_schema_without_reading_old_rows(kb_factory):
	kb = kb_factory({'a.md': '鲸鱼'})
	kb.sync()
	kb.store.conn.execute('DROP TABLE docs')
	kb.store.conn.execute('CREATE TABLE docs (obsolete TEXT)')
	kb.store.set_meta_many({'schema_version': '0'})
	root = kb.root
	kb.close()
	assert KnowledgeBase.rebuild(root).complete
	with KnowledgeBase(root) as reopened:
		assert reopened.search('鲸鱼', options=NO_WRITE).results
		assert reopened.store.get_meta('schema_version') == '4'

def test_rebuild_lock_conflict_leaves_existing_index(kb_factory):
	kb = kb_factory({'a.md': '鲸鱼'})
	kb.sync()
	lock = IndexLock(kb.config.index_dir)
	assert lock.acquire(0)
	try:
		with pytest.raises(SyncError) as caught:
			KnowledgeBase.rebuild(kb.root, wait=False)
		assert caught.value.stage == 'lock'
		assert not caught.value.may_have_changes
		assert kb.search('鲸鱼', options=NO_WRITE).results
	finally:
		lock.release()

def test_failed_rebuild_is_visible_after_reopening_and_retry(kb_factory):
	kb = kb_factory({'a.md': '鲸鱼', 'bad.md': b'\xff\xff'})
	root = kb.root
	kb.close()
	with pytest.raises(SyncError) as caught:
		KnowledgeBase.rebuild(root)
	assert caught.value.stage == 'completeness'
	assert caught.value.may_have_changes
	assert caught.value.issues[0].doc_id == 'bad.md'
	with KnowledgeBase(root) as reopened:
		assert reopened.sync_status().incomplete
		assert reopened.search('鲸鱼', options=NO_WRITE).results
	write(root, 'bad.md', '海豚')
	assert KnowledgeBase.rebuild(root).complete

def test_rebuild_interrupted_during_sync_stays_incomplete(kb_factory):
	kb = kb_factory({'a.md': '鲸鱼', 'b.md': '海豚'})
	root = kb.root
	kb.close()

	def interrupt(done, total):
		raise KeyboardInterrupt

	with pytest.raises(KeyboardInterrupt):
		KnowledgeBase.rebuild(root, progress=interrupt)
	with KnowledgeBase(root) as reopened:
		assert reopened.sync_status().state == 'running_or_interrupted'
	assert KnowledgeBase.rebuild(root, wait=False).complete

def test_rebuild_regenerates_vectors_without_removing_models(kb_factory, tmp_path):
	model = make_embedder_dir(tmp_path / 'models' / 'bge-small-zh-v1.5', ['鲸鱼'])
	kb = kb_factory({'a.md': '鲸鱼'}, config=yaml_config(dense={'enabled': True}, models_dir=str(model.parent)))
	kb.sync()
	kb.store.conn.execute("UPDATE vector_cache SET vec = X'00'")
	root = kb.root
	kb.close()
	assert KnowledgeBase.rebuild(root).complete
	assert (model / 'model.onnx').is_file()
	with KnowledgeBase(root) as reopened:
		assert reopened.search('鲸鱼', options=SearchOptions(sync=False, mode='dense')).results

def test_rebuild_new_custom_index_and_invalid_options(tmp_path):
	write(tmp_path, 'wensuo.yaml', yaml_config())
	write(tmp_path, 'a.md', '鲸鱼')
	config = replace(load_config(tmp_path), index_dir=tmp_path / 'custom-index')
	assert KnowledgeBase.rebuild(tmp_path, config=config).complete
	assert (config.index_dir / 'index.sqlite').is_file()
	with pytest.raises(ConfigError, match='wait'):
		KnowledgeBase.rebuild(tmp_path, wait='yes')
	with pytest.raises(ConfigError, match='progress'):
		KnowledgeBase.rebuild(tmp_path, progress='callback')
	with pytest.raises(ConfigError, match='独立索引目录'):
		KnowledgeBase.rebuild(tmp_path, config=replace(config, index_dir=tmp_path))
	with pytest.raises(ConfigError, match='模型目录'):
		KnowledgeBase.rebuild(tmp_path, config=replace(config, models_dir=config.index_dir / 'parsed'))

def test_rebuild_preserves_open_wal_snapshot_without_unlinking_database(kb_factory):
	kb = kb_factory({'a.md': '# 旧标题\n\n鲸鱼'})
	kb.sync()
	database = kb.config.index_dir / 'index.sqlite'
	inode = database.stat().st_ino
	write(kb.root, 'a.md', '# 新标题\n\n海豚')
	with ThreadPoolExecutor(max_workers=1) as pool, kb.store.snapshot():
		assert kb.store.get_doc('a.md')['title'] == '旧标题'
		assert pool.submit(KnowledgeBase.rebuild, kb.root).result(timeout=10).complete
		assert kb.store.get_doc('a.md')['title'] == '旧标题'
	assert kb.store.get_doc('a.md')['title'] == '新标题'
	assert database.stat().st_ino == inode

def test_rebuild_cleanup_failure_is_not_hidden(kb_factory, monkeypatch):
	import axc_wensuo.store as store_module

	kb = kb_factory({'a.md': '鲸鱼'})
	kb.sync()
	(kb.config.index_dir / 'parsed').mkdir()
	root = kb.root
	kb.close()

	def fail(path):
		raise PermissionError('cache cleanup denied')

	with monkeypatch.context() as patch:
		patch.setattr(store_module.shutil, 'rmtree', fail)
		with pytest.raises(SyncError) as caught:
			KnowledgeBase.rebuild(root)
	assert caught.value.stage == 'rebuild' and caught.value.may_have_changes
	with KnowledgeBase(root) as reopened:
		assert reopened.sync_status().state == 'running_or_interrupted'
	assert KnowledgeBase.rebuild(root, wait=False).complete
