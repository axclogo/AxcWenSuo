"""Required tokenizer symbols for ONNX inputs. ONNX 输入所需的分词符号。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from axc_wensuo.errors import WenSuoRuntimeError

if TYPE_CHECKING:
	from tokenizers import Tokenizer


def special_ids(tokenizer: Tokenizer) -> tuple[int, int]:
	cls = tokenizer.token_to_id('[CLS]')
	sep = tokenizer.token_to_id('[SEP]')
	if cls is None or sep is None:
		raise WenSuoRuntimeError('tokenizer.json 缺少 [CLS] / [SEP] 记号')
	return cls, sep
