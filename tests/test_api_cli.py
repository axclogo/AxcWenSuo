from __future__ import annotations

import json
import re
import socket

import pytest
from helpers import run_cli, search, write

DOC = '# 甲文档\n\n蓝色鲸鱼在深海游动。\n'


def test_cli_exit_codes(kb_factory):
	kb = kb_factory({'甲.md': DOC})
	root = kb.root
	assert run_cli(root, 'search', '鲸鱼').returncode == 0
	assert run_cli(root, 'search', 'zzzz').returncode == 1
	assert run_cli(root, 'read', '不存在.md').returncode == 1
	assert run_cli(root, 'show', 'deadbeefdeadbeef').returncode == 1
	assert run_cli(root, 'search', '鲸鱼', '--min-score', '0.5').returncode == 2
	assert run_cli(root, 'search', '!!!').returncode == 2
	assert run_cli(root, 'search', '鲸鱼', '--top-k', '0').returncode == 2

	error = run_cli(root, 'search', '!!!', '--format', 'json')
	assert error.returncode == 2
	payload = json.loads(error.stdout)
	assert payload['error']['code'] == 2
	assert payload['schema_version'] == 1

def test_missing_model_is_runtime_error(tmp_path):
	root = tmp_path / 'kb'
	root.mkdir()
	write(root, '甲.md', DOC)
	write(root, 'wensuo.yaml', 'dense:\n  enabled: true\n')
	result = run_cli(root, 'search', '鲸鱼')
	assert result.returncode == 3
	assert '向量模型未就绪' in result.stderr
	result = run_cli(root, 'search', '鲸鱼', '--format', 'json')
	assert result.returncode == 3
	assert json.loads(result.stdout)['error']['code'] == 3

def test_cli_text_format(kb_factory):
	kb = kb_factory({'甲.md': DOC})
	result = run_cli(kb.root, 'search', '鲸鱼')
	assert result.returncode == 0
	lines = result.stdout.splitlines()
	assert re.fullmatch(r'\[1\] \d+\.\d{4} 甲\.md L\d+-\d+', lines[0])
	assert lines[1] == '甲文档'
	assert any('鲸鱼' in line for line in lines[2:])

def test_cli_text_missing_identifiers_and_truncation(kb_factory):
	kb = kb_factory({'甲.md': '# 甲\n\n' + '长内容' * 50 + '\n'})
	result = run_cli(kb.root, 'search', 'zz_flag 长内容', '--max-chars', '20')
	lines = result.stdout.splitlines()
	assert lines[0] == '知识库中未出现：zz_flag'
	assert lines[1] == ''
	assert lines[2].startswith('[1] ')
	assert lines[-1].endswith('…')

def test_cli_json_structure(kb_factory):
	kb = kb_factory({'甲.md': DOC})
	result = run_cli(kb.root, 'search', '鲸鱼', '--format', 'json')
	payload = json.loads(result.stdout)
	assert payload['schema_version'] == 1
	assert payload['query'] == '鲸鱼'
	assert isinstance(payload['stale'], bool)
	assert payload['score_kind'] == 'rank_only'
	assert payload['identifiers'] == []
	assert payload['missing_identifiers'] == []
	hit = payload['results'][0]
	assert set(hit) == {
		'rank',
		'chunk_id',
		'doc_id',
		'doc_sha256',
		'doc_title',
		'scope',
		'title_path',
		'location',
		'score',
		'sources',
		'text',
		'truncated',
		'expanded',
	}
	assert hit['location']['kind'] == 'lines'
	assert hit['sources']['lexical'] >= 1

def test_cli_docs_scopes_doctor_gaps(kb_factory):
	kb = kb_factory({'甲.md': DOC})
	docs = json.loads(run_cli(kb.root, 'docs', '--format', 'json').stdout)
	assert docs['docs'][0]['doc_id'] == '甲.md'
	scopes = json.loads(run_cli(kb.root, 'scopes', '--format', 'json').stdout)
	assert scopes['scopes'][0]['scope'] == '_root'

	sync = json.loads(run_cli(kb.root, 'sync', '--format', 'json').stdout)
	assert sync['schema_version'] == 1
	assert sync['chunks_total'] >= 1
	assert set(sync) >= {'added', 'modified', 'deleted', 'skipped', 'failed', 'chunks_total', 'seconds'}

	doctor = json.loads(run_cli(kb.root, 'doctor', '--format', 'json').stdout)
	assert doctor['docs'] == 1
	assert doctor['dense']['enabled'] is False
	assert set(doctor) >= {
		'root',
		'index_dir',
		'config_files',
		'docs',
		'chunks',
		'scopes',
		'file_types',
		'skipped',
		'failed',
		'dense',
		'rerank',
		'index_bytes',
	}

	run_cli(kb.root, 'search', 'missing_ident')
	gaps = json.loads(run_cli(kb.root, 'gaps', '--format', 'json').stdout)
	assert gaps['gaps'][0]['query'] == 'missing_ident'
	run_cli(kb.root, 'gaps', '--clear')
	assert json.loads(run_cli(kb.root, 'gaps', '--format', 'json').stdout)['gaps'] == []

def test_cli_read_text_and_offsets(kb_factory):
	text = '# 标题\n\n第一段内容。\n'
	kb = kb_factory({'甲.md': text})
	result = run_cli(kb.root, 'read', '甲.md')
	assert result.returncode == 0
	assert result.stdout == text
	result = run_cli(kb.root, 'read', '甲.md', '--offset', '2', '--max-chars', '5', '--format', 'json')
	payload = json.loads(result.stdout)
	assert payload['offset'] == 2
	assert payload['text'] == text[2:7]
	assert payload['next_offset'] == 7

def test_cli_version_and_help():
	assert 'ws ' in run_cli('.', '--version').stdout
	help_result = run_cli('.')
	assert help_result.returncode == 0
	assert 'usage: ws' in help_result.stdout

def test_python_api_matches_cli_json(kb_factory):
	kb = kb_factory({'甲.md': DOC})
	kb.sync()
	api = search(kb, '鲸鱼', sync=False).to_dict()
	cli = json.loads(run_cli(kb.root, 'search', '鲸鱼', '--format', 'json', '--no-sync').stdout)
	api.pop('stale')
	cli.pop('stale')
	assert api == cli


def test_offline_search_does_not_open_socket(kb_factory, monkeypatch):
	kb = kb_factory({'甲.md': DOC})
	kb.sync()

	def blocked(*args, **kwargs):
		raise AssertionError('检索不应访问网络')

	monkeypatch.setattr(socket, 'socket', blocked)
	monkeypatch.setattr(socket, 'create_connection', blocked)
	result = search(kb, '鲸鱼', sync=False)
	assert result.results

def _serve_release(monkeypatch, files: dict[str, bytes], hashes: dict[str, str]):
	"""Serve release files locally instead of GitHub. 用本地字节代替 GitHub 下载。"""
	import io
	import urllib.request

	from axc_wensuo import embedder_meta

	monkeypatch.setattr(embedder_meta, 'MODEL_FILES', hashes)

	def fake_urlopen(url, timeout=None):
		name = url.rsplit('/', 1)[-1]
		assert url == embedder_meta.download_url(name)
		return io.BytesIO(files[name])

	monkeypatch.setattr(urllib.request, 'urlopen', fake_urlopen)


def test_models_download_verifies_and_writes_files(tmp_path, monkeypatch):
	import hashlib

	from axc_wensuo.dense import download_model

	files = {'model.onnx': b'onnx-bytes', 'tokenizer.json': b'{}'}
	_serve_release(monkeypatch, files, {name: hashlib.sha256(data).hexdigest() for name, data in files.items()})
	written = download_model(tmp_path)
	assert [path.read_bytes() for path in written] == [files['model.onnx'], files['tokenizer.json']]
	assert not list(tmp_path.rglob('*.part'))


def test_models_download_rejects_checksum_mismatch(tmp_path, monkeypatch):
	from axc_wensuo.dense import download_model
	from axc_wensuo.errors import WenSuoRuntimeError

	files = {'model.onnx': b'tampered', 'tokenizer.json': b'{}'}
	_serve_release(monkeypatch, files, {'model.onnx': '0' * 64, 'tokenizer.json': '0' * 64})
	with pytest.raises(WenSuoRuntimeError, match='SHA-256'):
		download_model(tmp_path)
	assert not (tmp_path / 'bge-small-zh-v1.5' / 'model.onnx').exists()
	assert not list(tmp_path.rglob('*.part'))


def test_release_hashes_are_published():
	from axc_wensuo import embedder_meta

	assert embedder_meta.release_published()
	assert all(len(value) == 64 for value in embedder_meta.MODEL_FILES.values())


def test_cli_sync_text_report_goes_to_stderr(kb_factory):
	kb = kb_factory({'甲.md': DOC})
	result = run_cli(kb.root, 'sync')
	assert result.returncode == 0
	assert result.stdout == ''
	assert '新增 1' in result.stderr


def test_cli_argparse_error_json(kb_factory):
	kb = kb_factory({'甲.md': DOC})
	result = run_cli(kb.root, 'search', '--top-k', 'abc', '--format', 'json')
	assert result.returncode == 2
	payload = json.loads(result.stdout)
	assert payload['error']['code'] == 2
	assert 'top-k' in payload['error']['message']

def test_sync_progress_for_many_files(kb_factory):
	files = {f'文档/{index:02d}.md': f'# 文档 {index}\n\n内容 {index}。\n' for index in range(25)}
	kb = kb_factory(files)
	result = run_cli(kb.root, 'sync')
	assert result.returncode == 0
	assert '同步 25/25' in result.stderr

def test_corrupt_index_is_runtime_error(kb_factory):
	kb = kb_factory({'甲.md': DOC})
	kb.sync()
	index_dir = kb.config.index_dir
	kb.close()
	for name in ('index.sqlite', 'index.sqlite-wal', 'index.sqlite-shm'):
		(index_dir / name).unlink(missing_ok=True)
	(index_dir / 'index.sqlite').write_bytes(b'not a sqlite database')
	result = run_cli(kb.root, 'search', '鲸鱼')
	assert result.returncode == 3
	assert '无法打开索引' in result.stderr


def test_show_json_matches_result_element(kb_factory):
	kb = kb_factory({'甲.md': DOC})
	hit = search(kb, '鲸鱼').results[0].to_dict()
	result = run_cli(kb.root, 'show', hit['chunk_id'], '--format', 'json')
	assert result.returncode == 0
	shown = json.loads(result.stdout)
	assert 'rank' not in shown
	assert shown['schema_version'] == 1
	assert shown['score'] is None
	assert shown['sources'] == {}
	assert shown['ordinal'] == 0
	element_keys = set(hit) - {'rank'}
	assert set(shown) == element_keys | {'schema_version', 'ordinal'}
	for key in element_keys - {'score', 'sources'}:
		assert shown[key] == hit[key]


@pytest.mark.parametrize('limit', ['0', '-1'])
def test_gaps_limit_must_be_positive(kb_factory, limit):
	kb = kb_factory({'甲.md': DOC})
	result = run_cli(kb.root, 'gaps', '--limit', limit, '--format', 'json')
	assert result.returncode == 2
	assert json.loads(result.stdout)['error']['code'] == 2




def test_public_api_exports():
	import axc_wensuo

	assert {'Filters', 'KnowledgeBase', 'SearchOptions', 'ReadOptions', 'ListDocsOptions'} <= set(axc_wensuo.__all__)
	assert axc_wensuo.Filters(tags=('a',)).normalized().tags == ('a',)
