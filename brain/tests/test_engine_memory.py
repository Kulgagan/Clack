"""What the MLX engine keeps in memory: one set of KV arrays per conversation, few checkpoints, one tokenizer for two models, and no
table of input words. No model is loaded: the caches are real, the numbers in them are made up."""

import mlx.core as mx
import mlx.nn as nn
from mlx_lm.models.cache import ArraysCache, KVCache

from clack_brain.llm import mlx_engine as M
from clack_brain.llm.word_table import WordTable, use_file


class LM:
    def make_cache(self):
        return [KVCache(), ArraysCache(1)]


def conversation(steps: list[int], pinned: set[int] = frozenset()):
    """An engine and a conversation that grew by so many tokens at a time, with a checkpoint after each. Token n holds the number n."""
    e = M.MLXEngine("none")
    e.lm = LM()
    st = e._new_state()
    for n in steps:
        grow(st, n)
        e._add_checkpoint(st, pinned=len(st.keys) in pinned)
    return e, st


def grow(st, n: int) -> None:
    a = len(st.keys)
    x = mx.broadcast_to(mx.arange(a, a + n, dtype=mx.float32)[None, None, :, None], (1, 1, n, 4))
    st.cache[0].update_and_fetch(x, x)
    st.cache[1][0] = mx.array([a + n])
    st.keys += range(a, a + n)
    st.next_pos = a + n
    mx.eval(st.cache[0].keys, st.cache[0].values, st.cache[1][0])


def test_a_checkpoint_holds_no_copy_of_the_conversation():
    """The eight-hour soak: 11.3 GB instead of 9, partly the same conversation up to four times, one for each time it had grown."""
    e, st = conversation([300, 300, 300], pinned={300})
    grow(st, 300)  # and none that is left behind when it grows after the last one
    held = [a for cp in st.checkpoints for layer in cp.layers for a in layer[1:] if isinstance(a, mx.array)]
    assert held == [] and [cp.layers[0] for cp in st.checkpoints] == [("kv", 0), ("kv", 300), ("kv", 600), ("kv", 900)]


def test_going_back_and_on_again_reads_the_same():
    e, st = conversation([300, 300, 300], pinned={300})
    first = next(cp for cp in st.checkpoints if cp.n_tokens == 300)
    e._restore(st, first)
    assert len(st.keys) == st.cache[0].offset == 300 and st.cache[1][0].item() == 300
    grow(st, 40)
    assert st.cache[0].keys[0, 0, :340, 0].tolist() == list(range(340))
    fork = e._cache_from_layers(e._layers(st, first))
    grow(st, 700)  # the conversation goes on, the fork does not notice
    assert fork[0].keys.shape[2] == 300 and fork[0].keys[0, 0, :, 0].tolist() == list(range(300))


def test_what_a_long_task_needed_is_given_back():
    e, st = conversation([300, 6000], pinned={300})
    e._restore(st, next(cp for cp in st.checkpoints if cp.n_tokens == 300))
    assert st.cache[0].keys.shape[2] == 300 == st.cache[0].offset
    grow(st, 10)
    assert st.cache[0].keys[0, 0, :310, 0].tolist() == list(range(310))
    e._restore(st, st.checkpoints[0])  # and to the very start
    grow(st, 5)
    assert st.cache[0].keys[0, 0, :5, 0].tolist() == list(range(5))


def test_few_checkpoints_and_the_ones_that_are_used():
    e, st = conversation([100] * 9, pinned={100, 500})
    assert [cp.n_tokens for cp in st.checkpoints] == [0, 100, 500, 900]


class Tokenizer:
    def __init__(self, template):
        self.table, self.chat_template = {"a": 1}, template


def folder(tmp_path, name: str, words: str, template: str = "t"):
    d = tmp_path / name
    d.mkdir()
    (d / "tokenizer.json").write_text(words)
    (d / "chat_template.jinja").write_text(template)
    return str(d)


def test_two_models_with_the_same_words_have_one_tokenizer(tmp_path):
    big, small, other = folder(tmp_path, "9b", "words", "big"), folder(tmp_path, "2b", "words", "small"), folder(tmp_path, "x", "others")
    assert M.shared_tokenizer(small) is None  # nothing is loaded yet
    tok = M._TOKENIZERS[M.tokenizer_files(big)] = Tokenizer("big")
    mine = M.shared_tokenizer(small)
    assert mine.table is tok.table and (mine.chat_template, tok.chat_template) == ("small", "big")
    assert M.shared_tokenizer(other) is None
    del tok, mine
    assert M.shared_tokenizer(small) is None  # the big one is gone: nothing holds on to it


class Lang(nn.Module):
    """As the 9B's language model: a table for what it reads, and one of its own for what it writes, if `own`."""

    def __init__(self, table, own: bool = True):
        super().__init__()
        self.model = nn.Module()
        self.model.embed_tokens = table
        if own:
            self.lm_head = nn.Linear(8, 8)


def test_the_table_of_words_is_read_from_the_file(tmp_path):
    q = nn.QuantizedEmbedding.from_embedding(nn.Embedding(300, 128), group_size=64, bits=4)
    q.scales, q.biases = q.scales.astype(mx.bfloat16), q.biases.astype(mx.bfloat16)
    name = "language_model.model.embed_tokens"
    mx.save_safetensors(str(tmp_path / "model-1.safetensors"), {f"{name}.weight": q.weight, "other": mx.zeros(3)})
    mx.save_safetensors(str(tmp_path / "model-2.safetensors"), {f"{name}.scales": q.scales, f"{name}.biases": q.biases})
    lang, ids = Lang(q), mx.array([[0, 299, 7, 7]])
    assert use_file(lang, str(tmp_path))
    assert isinstance(lang.model.embed_tokens, WordTable) and "embed_tokens" not in lang.model.parameters()
    got = lang.model.embed_tokens(ids)
    assert got.dtype == mx.bfloat16 and mx.array_equal(got, q(ids)).item()
    assert mx.array_equal(lang.model.embed_tokens(mx.argmax(mx.array([[0.0, 1.0]]), axis=-1)), q(mx.array([1]))).item()  # still being chosen


def test_a_table_that_is_also_written_with_or_not_in_the_file_stays(tmp_path):
    q = nn.QuantizedEmbedding.from_embedding(nn.Embedding(300, 128), group_size=64, bits=4)
    assert not use_file(Lang(q, own=False), str(tmp_path))
    lang = Lang(q)
    assert not use_file(lang, str(tmp_path)) and lang.model.embed_tokens is q  # no such file
