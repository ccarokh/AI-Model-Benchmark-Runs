#!/usr/bin/env python3
"""Convert a Qwen3 model with an SPM-style BPE tokenizer (Metaspace + byte fallback, no tokenizer.model) to GGUF.

llama.cpp's converter rejects Prelude 9B ("BPE pre-tokenizer was not recognized"). The tokenizer has the same shape as
Gemma 4's: spaces become U+2581, merges run on raw UTF-8. This wrapper only replaces the vocabulary step; the llama.cpp
source stays untouched. Which variant is right is decided by tokenizer_compare.py, not by this file.

    prelude_convert.py <llama.cpp source> <gemma4|sarvam-moe|llama-hf> <arguments of convert_hf_to_gguf.py ...>
"""
import re
import sys

src, variant = sys.argv[1], sys.argv[2]
sys.path[:0] = [src, f"{src}/gguf-py"]
sys.argv = ["convert_hf_to_gguf.py", *sys.argv[3:]]

import gguf  # noqa: E402
import convert_hf_to_gguf  # noqa: E402
from conversion import qwen  # noqa: E402


def set_vocab(self):
    if variant == "llama-hf":
        self._set_vocab_llama_hf()
        self.gguf_writer.add_add_space_prefix(False)
        return
    self.get_vocab_base_pre = lambda tokenizer: variant
    tokens, types, pre = self.get_vocab_base()
    types = [gguf.TokenType.BYTE if re.fullmatch(r"<0x[0-9A-F]{2}>", tok) else typ for tok, typ in zip(tokens, types)]
    self.gguf_writer.add_tokenizer_model("gpt2")
    self.gguf_writer.add_tokenizer_pre(pre)
    self.gguf_writer.add_token_list(tokens)
    self.gguf_writer.add_token_types(types)
    gguf.SpecialVocab(self.dir_model, load_merges=True).add_to_gguf(self.gguf_writer)


qwen.Qwen3Model.set_vocab = set_vocab
convert_hf_to_gguf.main()
