"""Fail-fast contracts without compatibility paths. 无兼容路径的显式失败契约。"""

from __future__ import annotations

import json

import pytest
from helpers import make_embedder_dir, make_reranker_dir

from axc_wensuo import ConfigError, KnowledgeBase, ListDocsOptions, SearchOptions, SyncError, WenSuoRuntimeError
from axc_wensuo.config import load_config
from axc_wensuo.parsers.base import ParseError
from axc_wensuo.parsers.markdown import parse_markdown


@pytest.mark.parametrize('header', ['title: [', 'title: x', '[a, b]', 'tags: [valid, 42]', 'scope: 42'])
def test_invalid_front_matter_is_not_indexed(kb_factory, header):
	ending = '' if header == 'title: x' else '---\n'
	kb = kb_factory({'bad.md': f'---\n{header}\n{ending}正文\n'})
	with pytest.raises(SyncError) as caught:
		kb.search('正文', options=SearchOptions(strict=True))
	assert caught.value.issues[0].doc_id == 'bad.md'
	assert kb.list_docs(options=ListDocsOptions(sync=False)).docs == []

def test_yaml_error_keeps_cause():
	with pytest.raises(ParseError) as caught:
		parse_markdown('bad.md', '---\ntitle: [\n---\n')
	assert caught.value.__cause__ is not None

def test_explicit_missing_config_is_not_defaulted(tmp_path):
	with pytest.raises(ConfigError):
		load_config(tmp_path, kb_config_file=tmp_path / 'missing.yaml')

def test_old_index_is_rejected_without_migration(kb_factory):
	kb = kb_factory({'a.md': '正文'})
	kb.sync()
	kb.store.set_meta_many({'schema_version': '3'})
	with pytest.raises(WenSuoRuntimeError, match='不兼容'):
		KnowledgeBase(kb.root)

def test_parser_version_change_reprocesses_unchanged_source(kb_factory):
	kb = kb_factory({'a.md': '正文'})
	kb.sync()
	kb.store.conn.execute("UPDATE docs SET parser = 'markdown:0'")
	assert kb.sync().modified == ['a.md']

def test_corrupt_index_json_does_not_become_empty_metadata(kb_factory):
	kb = kb_factory({'a.md': '正文'})
	kb.sync()
	kb.store.conn.execute("UPDATE chunks SET location = ''")
	with pytest.raises(WenSuoRuntimeError, match='JSON'):
		kb.search('正文', options=SearchOptions(sync=False, record_gaps=False))

@pytest.mark.parametrize('field,value', [('temperature', -1), ('bias', float('nan')), ('max_length', 2)])
def test_invalid_rerank_calibration_fails(tmp_path, field, value):
	from axc_wensuo.rerank import load_rerank_meta

	model = make_reranker_dir(tmp_path / 'model', ['正文'], {})
	meta_path = model / 'model_meta.json'
	meta = json.loads(meta_path.read_text())
	meta[field] = value
	meta_path.write_text(json.dumps(meta), encoding='utf-8')
	with pytest.raises(WenSuoRuntimeError):
		load_rerank_meta(model)

def test_wrong_embedder_output_is_not_selected(tmp_path):
	import onnx

	from axc_wensuo.dense import Embedder

	directory = make_embedder_dir(tmp_path / 'model', ['正文'])
	model = onnx.load(directory / 'model.onnx')
	model.graph.output[0].name = 'wrong'
	model.graph.node[-1].output[0] = 'wrong'
	onnx.save(model, directory / 'model.onnx')
	with pytest.raises(WenSuoRuntimeError, match='embedding'):
		Embedder(directory, threads=1)

def test_special_tokens_are_not_guessed():
	from tokenizers import Tokenizer, models, processors

	from axc_wensuo.model_tokens import special_ids

	tokenizer = Tokenizer(models.WordLevel({'<s>': 0, '</s>': 1, '[UNK]': 2}, unk_token='[UNK]'))
	tokenizer.post_processor = processors.TemplateProcessing(
		single='<s> $A </s>', special_tokens=[('<s>', 0), ('</s>', 1)]
	)
	assert tokenizer.encode('').ids == [0, 1]
	with pytest.raises(WenSuoRuntimeError, match='CLS'):
		special_ids(tokenizer)

def test_docling_resources_belong_to_instance_and_close(kb_factory):
	first = kb_factory({'a.md': '正文'})
	second = KnowledgeBase(first.root)
	first._docling._converter = object()
	assert second._docling._converter is None
	first.close()
	assert first._docling._converter is None
	second.close()

def test_cache_missing_required_field_is_corruption(tmp_path):
	from axc_wensuo.parsers.base import Block, ParsedDocument
	from axc_wensuo.parsers.docling import _read_cache, _to_cache

	parsed = ParsedDocument('a.pdf', 'a', '正文', [Block('paragraph', 0, 2, '正文')])
	data = _to_cache(parsed)
	del data['blocks'][0]['level']
	path = tmp_path / 'cache.json'
	path.write_text(json.dumps(data), encoding='utf-8')
	with pytest.raises(WenSuoRuntimeError, match='缓存损坏'):
		_read_cache(path, 'a.pdf')

def test_sync_does_not_repair_missing_required_state(kb_factory):
	kb = kb_factory({'a.md': '正文'})
	kb.sync()
	kb.store.conn.execute("DELETE FROM meta WHERE key = 'sync_state'")
	with pytest.raises(SyncError, match='同步状态'):
		kb.sync(strict=True)
	assert kb.store.get_meta('sync_state') is None

def test_incomplete_location_is_corruption(kb_factory):
	kb = kb_factory({'a.md': '正文'})
	kb.sync()
	kb.store.conn.execute('UPDATE chunks SET location = ?', ('{"kind":"lines"}',))
	with pytest.raises(WenSuoRuntimeError, match='位置数据损坏'):
		kb.search('正文', options=SearchOptions(sync=False, record_gaps=False))

def test_eval_flag_does_not_coerce_strings(tmp_path):
	from axc_wensuo.evaluate import load_queries

	path = tmp_path / 'eval.jsonl'
	path.write_text(json.dumps({'query': '正文', 'no_answer': 'false'}), encoding='utf-8')
	with pytest.raises(ConfigError, match='no_answer'):
		load_queries(path)

@pytest.mark.parametrize('output', [[[1, 2, 3]], [[float('nan')]], [[[1]]]])
def test_rerank_rejects_invalid_output(tmp_path, monkeypatch, output):
	import numpy as np

	from axc_wensuo.rerank import Reranker

	model = make_reranker_dir(tmp_path / 'model', ['正文'], {})
	reranker = Reranker(model, threads=1)
	monkeypatch.setattr(reranker, '_run', lambda sequences: np.asarray(output))
	with pytest.raises(WenSuoRuntimeError, match='logits'):
		reranker.score('正文', [([], '正文')])
