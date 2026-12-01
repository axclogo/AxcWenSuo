"""Default embedder release constants. 默认向量模型发布常量。"""

from __future__ import annotations

MODEL_NAME = 'bge-small-zh-v1.5'
RELEASE_TAG = 'models-v1'
RELEASE_BASE = f'https://github.com/axclogo/AxcWenSuo/releases/download/{RELEASE_TAG}/'
MODEL_FILES: dict[str, str | None] = {
	'model.onnx': '766903529093e202cd43e0f94a621c776b37085d36f48d3b42a623a308a0819e',
	'tokenizer.json': '48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26',
}
"""文件名 -> Release 文件的 SHA-256；``None`` 表示尚未发布。"""


def release_published() -> bool:
	return all(value is not None for value in MODEL_FILES.values())

def download_url(filename: str) -> str:
	return f'{RELEASE_BASE}{filename}'
