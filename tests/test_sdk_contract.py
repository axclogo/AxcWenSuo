"""Public SDK integration contracts. 公开 SDK 集成契约。"""

from __future__ import annotations

import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from helpers import make_embedder_dir, make_reranker_dir, write, yaml_config

from axc_wensuo import ConfigError, Filters, KnowledgeBase, ReadOptions, SearchOptions, SyncError, WenSuoRuntimeError
from axc_wensuo.models import Location
from axc_wensuo.store import IndexLock

NO_WRITE = SearchOptions(sync=False, record_gaps=False)
DOC = '# 标题\n\n鲸鱼以及 user_id 字段。\n'


def test_partial_sync_is_visible_and_strict_rejects_cached_failure(kb_factory):
	kb = kb_factory({'good.md': DOC, 'bad.csv': b'\xff\xff'})
	result = kb.search('鲸鱼')
	assert result.results and not result.stale
	assert result.sync_status.incomplete
	issue = result.sync_status.issues[0]
	assert issue.doc_id == 'bad.csv' and issue.reason and issue.stage == 'parse'
	for operation in (lambda: kb.sync(strict=True), lambda: kb.search('鲸鱼', options=SearchOptions(strict=True))):
		with pytest.raises(SyncError) as caught:
			operation()
		assert caught.value.stage == 'completeness'
		assert caught.value.may_have_changes
		assert caught.value.to_dict()['issues'][0]['doc_id'] == 'bad.csv'
	assert kb.search('鲸鱼', options=NO_WRITE).results
	(kb.root / 'bad.csv').unlink()
	assert kb.sync(strict=True).complete
	assert not kb.sync_status().incomplete


def test_sync_failure_marks_partial_commits_after_reopen(kb_factory, monkeypatch):
	kb = kb_factory({'a.md': DOC, 'b.md': DOC})
	kb.sync()
	write(kb.root, 'a.md', '# 新标题\n\n鲸鱼新内容。')
	write(kb.root, 'b.md', '# 新标题\n\n鲸鱼另一个新内容。')
	original = kb.store.upsert_doc

	def fail_second(doc):
		if doc['doc_id'] == 'b.md':
			raise sqlite3.OperationalError('simulated write failure')
		return original(doc)

	monkeypatch.setattr(kb.store, 'upsert_doc', fail_second)
	with pytest.raises(SyncError) as caught:
		kb.sync(strict=True)
	assert caught.value.stage == 'write' and caught.value.issues[0].doc_id == 'b.md'
	assert caught.value.may_have_changes
	kb.close()
	with KnowledgeBase(kb.root) as reopened:
		assert reopened.sync_status().state == 'running_or_interrupted'
		hits = reopened.search('鲸鱼', options=NO_WRITE).results
		assert '新内容' in next(hit.text for hit in hits if hit.doc_id == 'a.md')
		assert 'user_id' in next(hit.text for hit in hits if hit.doc_id == 'b.md')
		assert reopened.sync(strict=True).complete


def test_lock_conflict_is_distinct_from_incomplete(kb_factory):
	kb = kb_factory({'a.md': DOC})
	kb.sync(strict=True)
	lock = IndexLock(kb.config.index_dir)
	assert lock.acquire(0)
	try:
		result = kb.search('missing_abc', options=SearchOptions(record_gaps=False, diagnostics=True))
		assert result.results == [] and result.stale
		assert not result.sync_status.incomplete
		assert result.score_kind == 'rank_only' and result.missing_identifiers == ['missing_abc']
		assert result.diagnostics.returned == 0
		for operation in (lambda: kb.sync(strict=True, wait=False),
			lambda: kb.search('鲸鱼', options=SearchOptions(strict=True))):
			with pytest.raises(SyncError) as caught:
				operation()
			assert caught.value.stage == 'lock' and not caught.value.may_have_changes
	finally:
		lock.release()


def test_strict_search_holds_writer_lock_through_retrieval(kb_factory, monkeypatch):
	kb = kb_factory({'a.md': DOC})
	with KnowledgeBase(kb.root) as other:
		from axc_wensuo.lexical import LexicalIndex

		original = LexicalIndex.search

		def probe(index, *args):
			with pytest.raises(SyncError, match='lock'):
				other.sync(wait=False)
			return original(index, *args)

		monkeypatch.setattr(LexicalIndex, 'search', probe)
		assert kb.search('鲸鱼', options=SearchOptions(strict=True)).results
		assert other.sync(wait=False).complete


def test_query_reads_one_snapshot_during_concurrent_sync(kb_factory, monkeypatch):
	kb = kb_factory({'a.md': DOC})
	kb.sync()
	with KnowledgeBase(kb.root) as other:
		from axc_wensuo.lexical import LexicalIndex

		original = LexicalIndex.search

		def update_after_recall(index, *args):
			result = original(index, *args)
			write(kb.root, 'a.md', '# 替换\n\n山川。')
			other.sync()
			return result

		with monkeypatch.context() as patch:
			patch.setattr(LexicalIndex, 'search', update_after_recall)
			hit = kb.search('鲸鱼', options=NO_WRITE).results[0]
		assert hit.text.strip() == DOC.strip()
		assert hit.doc_sha256 == hashlib.sha256(DOC.encode()).hexdigest()
		assert not kb.search('鲸鱼', options=NO_WRITE).results


def test_lifecycle_thread_reentrancy_and_close(kb_factory):
	kb = kb_factory({'a.md': DOC})
	with ThreadPoolExecutor(max_workers=1) as worker:
		for action in (lambda: kb.search('鲸鱼'), kb.close, kb.sync_status):
			with pytest.raises(WenSuoRuntimeError, match='创建线程'):
				worker.submit(action).result()

	def progress(done, total):
		with pytest.raises(WenSuoRuntimeError, match='进行中'):
			kb.close()
		with pytest.raises(WenSuoRuntimeError, match='重入'):
			kb.search('鲸鱼')

	kb.sync(progress=progress)
	kb.close()
	kb.close()
	for action in (lambda: kb.search('鲸鱼'), kb.sync, kb.sync_status, lambda: kb.show('x'), kb.__enter__):
		with pytest.raises(WenSuoRuntimeError, match='已关闭'):
			action()


def test_request_candidates_and_diagnostics_do_not_change_config(kb_factory):
	kb = kb_factory({f'{i}.md': f'# 标题{i}\n\n鲸鱼。' for i in range(6)})
	result = kb.search('鲸鱼', top_k=5, options=SearchOptions(candidates=2, diagnostics=True))
	assert len(result.results) == 2
	assert result.diagnostics.lexical_candidates == result.diagnostics.unique_candidates == 2
	assert result.diagnostics.mode == 'lexical'
	assert not result.diagnostics.rerank_executed and result.diagnostics.rerank_inputs == 0
	assert kb.config.fusion.candidates == 50
	assert len(kb.search('鲸鱼').results) == 5


@pytest.mark.parametrize('value', [0, -1, True, 1.2, '5'])
def test_invalid_request_candidates_are_rejected(kb_factory, value):
	with pytest.raises(ConfigError, match='candidates'):
		kb_factory({'a.md': DOC}).search('鲸鱼', options=SearchOptions(candidates=value))


def test_filters_before_recall_and_filtered_identifier_scope(kb_factory):
	kb = kb_factory({
		'a.md': '---\ntags: [red, common]\n---\n# 强匹配\n鲸鱼 鲸鱼 鲸鱼 user_id',
		'b.md': '---\ntags: [blue, common]\n---\n# 弱匹配\n鲸鱼',
		'c.txt': '鲸鱼 user_id',
	})
	filters = Filters(doc_ids=('b.md', 'c.txt'), tags=('common',), tags_any=('red', 'blue'))
	options = SearchOptions(filters=filters, candidates=1, diagnostics=True)
	result = kb.search('鲸鱼 user_id', options=options)
	assert [hit.doc_id for hit in result.results] == ['b.md']
	assert not result.missing_identifiers
	assert result.diagnostics.filters['doc_ids'] == ['b.md', 'c.txt']
	result = kb.search('鲸鱼 user_id', options=SearchOptions(filters=filters, missing_scope='filtered'))
	assert result.missing_identifiers == ['user_id']
	assert {hit.doc_id for hit in kb.search('鲸鱼', options=SearchOptions(
		filters=Filters(file_types=('md', '.TXT')))).results} == {'a.md', 'b.md', 'c.txt'}
	assert len(kb.search('鲸鱼', options=SearchOptions(filters=Filters(doc_ids=(), tags_any=()))).results) == 3
	assert not kb.search('鲸鱼', options=SearchOptions(filters=Filters(doc_ids=('b.md%',)))).results


def test_unsupported_filters_and_missing_scope_rejected(kb_factory):
	with pytest.raises(TypeError):
		Filters(metadata={'owner': 'alice'})
	with pytest.raises(ConfigError):
		Filters(doc_ids='a.md')
	with pytest.raises(ConfigError, match='missing_scope'):
		kb_factory({'a.md': DOC}).search('鲸鱼', options=SearchOptions(missing_scope='other'))


def test_no_write_query_even_on_empty_missing_identifiers(kb_factory):
	kb = kb_factory({'a.md': DOC})
	kb.sync(strict=True)
	changes = kb.store.conn.total_changes
	statements = []
	kb.store.conn.set_trace_callback(statements.append)
	result = kb.search('missing_name', options=NO_WRITE)
	assert not result.results and result.missing_identifiers == ['missing_name']
	assert not kb.gaps().gaps
	assert kb.store.conn.total_changes == changes
	assert not any(line.startswith(('INSERT', 'UPDATE', 'DELETE', 'CREATE', 'BEGIN IMMEDIATE')) for line in statements)


def test_no_sync_requires_index_and_strict_requires_sync(kb_factory):
	kb = kb_factory({'a.md': DOC})
	with pytest.raises(WenSuoRuntimeError, match='尚未建立'):
		kb.search('鲸鱼', options=NO_WRITE)
	with pytest.raises(ConfigError, match='strict'):
		kb.search('鲸鱼', options=SearchOptions(sync=False, strict=True))


def test_source_versions_update_delete_and_reopen(kb_factory):
	kb = kb_factory({'a.md': DOC})
	hit = kb.search('鲸鱼').results[0]
	assert kb.show(hit.chunk_id).doc_sha256 == hit.doc_sha256
	assert kb.read('a.md', options=ReadOptions(expected_sha256=hit.doc_sha256)).doc_sha256 == hit.doc_sha256
	write(kb.root, 'a.md', '# 新标题\n\n鲸鱼新内容。')
	with pytest.raises(WenSuoRuntimeError, match='版本已变化'):
		kb.read('a.md', options=ReadOptions(sync=False, expected_sha256=hit.doc_sha256))
	assert kb.show(hit.chunk_id) is not None
	new = kb.search('鲸鱼').results[0]
	assert new.doc_sha256 != hit.doc_sha256 and kb.show(hit.chunk_id) is None
	kb.close()
	with KnowledgeBase(kb.root) as reopened:
		assert reopened.search('鲸鱼', options=NO_WRITE).results[0].doc_sha256 == new.doc_sha256
		(kb.root / 'a.md').unlink()
		reopened.sync(strict=True)
		assert reopened.show(new.chunk_id) is None and reopened.read('a.md') is None


@pytest.mark.parametrize('extension', ['py', 'js', 'ts', 'json', 'yaml', 'yml', 'toml', 'rst'])
def test_plain_text_formats_have_stable_lines(kb_factory, extension):
	kb = kb_factory({f'source.{extension}': 'first line\n鲸鱼 user_id\nlast line\n'})
	hit = kb.search('鲸鱼').results[0]
	assert hit.location.kind == 'lines' and hit.location.start <= 2 <= hit.location.end
	kb.sync(strict=True)
	assert kb.search('鲸鱼').results[0].chunk_id == hit.chunk_id
	assert kb.read(hit.doc_id).doc_sha256 == hit.doc_sha256


def test_explicit_unsupported_format_is_an_incomplete_sync(kb_factory):
	kb = kb_factory({'a.unknown': '鲸鱼'}, config=yaml_config(include=['**']))
	report = kb.sync()
	assert not report.complete and report.issues[0].doc_id == 'a.unknown'
	assert '不支持' in report.issues[0].reason
	with pytest.raises(SyncError):
		kb.sync(strict=True)


def test_mixed_locations_never_fabricate_a_precise_range():
	assert Location('sheet', sheet='a', row_start=1, row_end=2).union(
		Location('sheet', sheet='b', row_start=3, row_end=4)).to_dict() == {'kind': 'section'}
	assert Location('page', 1, 2).union(Location('section')).to_dict() == {'kind': 'section'}


def test_rerank_rank_is_authoritative_and_threshold_is_probability(kb_factory, tmp_path):
	docs = {'a.md': '# 篇\n\nuser_id 坏。', 'b.md': '# 篇\n\n好。'}
	model = tmp_path / 'reranker'
	make_reranker_dir(model, list(docs.values()) + ['篇 user_id'], {'好': 4, '坏': -4}, default_min_score=0)
	kb = kb_factory(docs, config=yaml_config(rerank={'model_dir': str(model), 'top_k': 2}))
	result = kb.search('篇 user_id', options=SearchOptions(min_score=0, diagnostics=True))
	assert [hit.rank for hit in result.results] == [1, 2]
	assert [hit.doc_id for hit in result.results] == ['a.md', 'b.md']
	assert result.results[0].score < result.results[1].score
	assert result.score_kind == 'calibrated' and result.diagnostics.rerank_inputs == 2
	assert result.diagnostics.rerank_executed and result.diagnostics.mode == 'rerank'
	assert all(hit.score == hit.sources['rerank'] for hit in result.results)
	assert [hit.doc_id for hit in kb.search('篇 user_id', options=SearchOptions(min_score=0.9)).results] == ['b.md']
	for threshold in (0, 0.1):
		with pytest.raises(ConfigError, match='min_score'):
			kb.search('篇', options=SearchOptions(mode='lexical', min_score=threshold))


def test_dense_filters_and_missing_vectors_fail_explicitly(kb_factory, tmp_path):
	models = tmp_path / 'models'
	make_embedder_dir(models / 'bge-small-zh-v1.5', [DOC, '鲸鱼'])
	kb = kb_factory({'a.md': DOC, 'b.md': DOC}, config=yaml_config(dense={'enabled': True}, models_dir=str(models)))
	result = kb.search('鲸鱼', options=SearchOptions(
		mode='dense', candidates=1, diagnostics=True, filters=Filters(doc_ids=('b.md',))))
	assert [hit.doc_id for hit in result.results] == ['b.md']
	assert result.diagnostics.dense_candidates == 1 and result.diagnostics.lexical_candidates == 0
	kb.store.conn.execute('UPDATE chunks SET vec = NULL')
	with pytest.raises(WenSuoRuntimeError, match='向量不完整'):
		kb.search('鲸鱼', options=NO_WRITE)
	assert kb.search('鲸鱼', options=SearchOptions(strict=True)).results


def test_lexical_layer_order_is_not_score_order(kb_factory, monkeypatch):
	from axc_wensuo.lexical import LexicalHit, LexicalIndex

	kb = kb_factory({'a.md': '# 甲\n\nuser_id', 'b.md': '# 乙\n\n普通内容'})
	kb.sync()
	rows = kb.store.conn.execute('SELECT id, chunk_id, doc_id FROM chunks ORDER BY doc_id').fetchall()
	hits = [LexicalHit(rows[1]['id'], rows[1]['chunk_id'], 10), LexicalHit(rows[0]['id'], rows[0]['chunk_id'], 1)]
	monkeypatch.setattr(LexicalIndex, 'search', lambda *args: hits)
	result = kb.search('user_id 内容', options=NO_WRITE)
	assert [hit.doc_id for hit in result.results] == ['a.md', 'b.md']
	assert [hit.rank for hit in result.results] == [1, 2]
	assert result.results[0].score < result.results[1].score
	assert result.score_kind == 'rank_only'


def test_missing_docs_extension_is_visible_in_strict_sync(kb_factory, monkeypatch):
	import axc_wensuo.source as source

	monkeypatch.setattr(source, 'docs_extra_available', lambda: False)
	kb = kb_factory({'a.md': DOC, 'b.pdf': b'placeholder'})
	with pytest.raises(SyncError) as caught:
		kb.sync(strict=True)
	assert caught.value.issues[0].doc_id == 'b.pdf'
	assert caught.value.issues[0].stage == 'scan'
	with KnowledgeBase(kb.root) as reopened:
		assert reopened.sync_status().issues[0].reason == '缺少 docs 扩展'


def test_legacy_index_status_is_unknown_until_sync(kb_factory):
	kb = kb_factory({'a.md': DOC})
	kb.sync()
	kb.store.conn.execute("DELETE FROM meta WHERE key IN ('sync_state', 'sync_issues')")
	assert kb.sync_status().state == 'unknown'
	assert kb.search('鲸鱼', options=NO_WRITE).sync_status.incomplete
	assert not kb.search('鲸鱼', options=SearchOptions(strict=True)).sync_status.incomplete


def test_scan_failure_is_structured_and_persisted(kb_factory, monkeypatch):
	import axc_wensuo.kb as kb_module

	kb = kb_factory({'a.md': DOC})
	kb.sync()

	def fail(*args):
		raise PermissionError('directory unreadable')

	monkeypatch.setattr(kb_module, 'scan', fail)
	with pytest.raises(SyncError) as caught:
		kb.search('鲸鱼', options=SearchOptions(strict=True))
	assert caught.value.stage == 'scan' and 'directory unreadable' in caught.value.issues[0].reason
	assert kb.sync_status().incomplete


def test_empty_rerank_result_keeps_diagnostics_and_validation(kb_factory, tmp_path):
	model = tmp_path / 'reranker'
	make_reranker_dir(model, [DOC, 'missing_name'], {}, default_min_score=None)
	kb = kb_factory({'a.md': DOC}, config=yaml_config(rerank={'model_dir': str(model)}))
	with pytest.raises(ConfigError, match='default_min_score'):
		kb.search('missing_name')
	result = kb.search('missing_name', options=SearchOptions(min_score=0, diagnostics=True))
	assert not result.results and result.score_kind == 'calibrated'
	assert result.diagnostics.rerank_enabled and not result.diagnostics.rerank_executed
	assert result.diagnostics.rerank_inputs == 0 and result.diagnostics.returned == 0
	assert not result.sync_status.incomplete


def test_tokenizer_change_reloads_embedder(kb_factory, tmp_path):
	models = tmp_path / 'models'
	model = make_embedder_dir(models / 'bge-small-zh-v1.5', [DOC, '鲸鱼'])
	kb = kb_factory({'a.md': DOC}, config=yaml_config(dense={'enabled': True}, models_dir=str(models)))
	kb.search('鲸鱼')
	previous = kb._embedder
	with (model / 'tokenizer.json').open('a') as handle:
		handle.write(' ')
	assert kb.search('鲸鱼', options=SearchOptions(strict=True)).results
	assert kb._embedder is not previous
	assert kb.store.dense_signature() == kb._embedder.identity


def test_strict_missing_model_includes_stage(kb_factory):
	kb = kb_factory({'a.md': DOC}, config=yaml_config(dense={'enabled': True}))
	with pytest.raises(SyncError) as caught:
		kb.search('鲸鱼', options=SearchOptions(strict=True))
	assert caught.value.stage == 'model'
	assert '向量模型未就绪' in caught.value.issues[0].reason
	assert kb.sync_status().incomplete


def test_read_detects_change_during_parse(kb_factory, monkeypatch):
	import axc_wensuo.kb as kb_module

	kb = kb_factory({'a.md': DOC})
	kb.sync()
	original = kb_module.parse_file

	def change(*args, **kwargs):
		parsed = original(*args, **kwargs)
		write(kb.root, 'a.md', 'changed')
		return parsed

	monkeypatch.setattr(kb_module, 'parse_file', change)
	with pytest.raises(WenSuoRuntimeError, match='读取期间'):
		kb.read('a.md', options=ReadOptions(sync=False))


def test_docling_source_change_is_not_cached_as_parse_failure(kb_factory, monkeypatch):
	import axc_wensuo.parsers.docling as adapter
	import axc_wensuo.source as source
	from axc_wensuo.parsers.base import ParsedDocument

	kb = kb_factory({'a.html': 'initial'})
	monkeypatch.setattr(source, 'docs_extra_available', lambda: True)
	monkeypatch.setattr(adapter, 'docling_available', lambda: True)
	monkeypatch.setattr(adapter, 'docling_version', lambda: 'test')

	def convert(path):
		write(kb.root, 'a.html', 'changed')
		return object()

	monkeypatch.setattr(adapter, '_convert', convert)
	monkeypatch.setattr(adapter, '_build', lambda *args: ParsedDocument('a.html', 'a', 'initial', []))
	with pytest.raises(SyncError, match='源文件发生变化') as caught:
		kb.sync(strict=True)
	assert caught.value.stage == 'parse'
	assert caught.value.issues[0].doc_id == 'a.html'
	assert not kb.doctor().failed
	assert not list((kb.config.index_dir / 'parsed').glob('*.json'))


def test_location_with_missing_boundaries_stays_imprecise():
	assert Location('page', None, None).union(Location('page', 2, 2)).to_dict() == {'kind': 'section'}
	assert Location('sheet', sheet='a').union(
		Location('sheet', sheet='a', row_start=1, row_end=2)).to_dict() == {'kind': 'section'}


def test_lock_io_failure_has_structured_context(kb_factory, monkeypatch):
	import filelock

	def fail(*args, **kwargs):
		raise PermissionError('lock directory denied')

	kb = kb_factory({'a.md': DOC})
	monkeypatch.setattr(filelock.FileLock, 'acquire', fail)
	with pytest.raises(SyncError) as caught:
		kb.search('鲸鱼', options=SearchOptions(strict=True))
	assert caught.value.stage == 'lock' and not caught.value.may_have_changes
	assert 'denied' in caught.value.issues[0].reason


def test_invalid_filter_and_policy_values_do_not_get_ignored(kb_factory):
	with pytest.raises(ConfigError, match='bool'):
		SearchOptions(record_gaps='false')
	with pytest.raises(ConfigError, match='空扩展名'):
		Filters(file_types=('.',)).normalized()


@pytest.mark.parametrize('entry', ['eval', 'unknown', '', None])
def test_gap_entry_rejects_unsupported_sources(entry):
	with pytest.raises(ConfigError, match='entry'):
		SearchOptions(entry=entry)


@pytest.mark.parametrize('entry', ['api', 'cli'])
def test_gap_recording_is_controlled_only_by_record_gaps(kb_factory, entry):
	kb = kb_factory({'a.md': DOC})
	kb.search('absent_marker', options=SearchOptions(entry=entry, record_gaps=False))
	assert not kb.gaps().gaps
	kb.search('absent_marker', options=SearchOptions(entry=entry, record_gaps=True))
	assert len(kb.gaps().gaps) == 1
	assert kb.gaps().gaps[0].entry == entry
