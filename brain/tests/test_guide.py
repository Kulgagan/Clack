"""Only actions that exist can be written (llm/guide.py), with a small vocabulary and without a model."""

from __future__ import annotations

import pytest

from clack_brain.llm.guide import FREE, Guide, Vocab

WORDS = ["CLICK", "DOUBLE", "RIGHT", "TYPE", "MENU", "DONE", "DR", "AG", "SC", "ROLL", "KEY", "S", ":", ":#", "#", "]", "[", " [", "[C", "].", "…]", "1", "2", "3", "12", " ", " >", " #", " Ada", " down", " up", "File", "Edit",
         " New", " Window", " Tab", " Show", " Side", "bar", " Status", " Bar", "Hello", ":no", "no", ".", "\n", "…", " Fenster", ">"]
END = 999


def as_bpe(text: str) -> str:
    """A word the way a byte-level vocabulary writes it. Calls: nothing."""
    from clack_brain.llm.guide import _byte_table
    back = {b: chr(c) for c, b in _byte_table().items()}
    return "".join(back[b] for b in text.encode())


VOCAB = Vocab({**{as_bpe(w): n for n, w in enumerate(WORDS)}, "<end>": END}, [END])
NUMBERS = ["1", "2", "12", "123"]
PATTERNS = [("[CLICK:#", NUMBERS, "]"), ("[DOUBLECLICK:#", NUMBERS, "]"), ("[TYPE:", FREE, "]"), ("[TYPE:#", ["1", "12"], " ", FREE, "]"), ("[DONE:", FREE, "]"),
            ("[MENU:", ["File > New Window", "File > New Tab", "File > Show Sidebar", "File > Show Status Bar", "Edit > Neues Fenster…"], "]"),
            ("[DRAG:#", NUMBERS, " > #", NUMBERS, "]"), ("[SCROLL:", ["down", "up"], "]"), ("[SCROLL:#", NUMBERS, " ", ["down", "up"], "]"), ("[KEY:", FREE, "]"), ("[KEYS:", FREE, "]")]


def after(text: str, patterns=PATTERNS):
    g = Guide(patterns)
    g.feed(text.encode())
    return g.next(VOCAB)


def may(text: str, patterns=PATTERNS) -> set[str]:
    n = after(text, patterns)
    assert n.kind == "only", n
    return {WORDS[i] for i in [*n.ids, *(VOCAB.starting(n.start) if n.start else [])]}


@pytest.mark.parametrize("written, sure", [
    ("Action:", " ["), ("Thought: it is on.\nAction:", " ["), ("Action: [DOUBLE", "CLICK"), ("Action: [SC", "ROLL"), ("Action: [DR", "AG"), ("Action: [KEY", ""), ("Action: [CLICK", ""),
    ("Action: [CLICK:#123", ""), ("Action: [CLICK:#2", ""), ("Action: [MENU:Edit", ""), ("Action: [MENU:File > New Window", "]"), ("Action: [DRAG:#2 > #123", "")])
def test_what_is_certain_is_written_without_the_model(written, sure):
    n = after(written)
    assert (n.text.decode() if n.kind == "force" else "") == sure


def test_only_what_is_there_can_be_chosen():
    assert may("Action: [CLICK:#1") == {"2", "]"}  # 1, 12, 123
    assert may("Action: [CLICK:#") == {"1", "2", "12"}
    assert may("Action: [MENU:") == {"File", "Edit"} and may("Action: [MENU:Edit") == {" ", " >"} and may("Action: [CLICK") == {":", ":#"}
    assert may("Action: [MENU:File > New") == {" ", " Window", " Tab"}
    assert may("Action: [MENU:File > Show") >= {" Side", " Status"} and " New" not in may("Action: [MENU:File > Show")
    assert may("Action: [SCROLL:#2") >= {" down", " up"}
    assert "CLICK" in may("Action: [") and "Hello" not in may("Action: [")


def test_a_field_number_is_one_of_the_fields_and_then_the_text_is_free():
    assert {":", ":#"} <= may("Action: [TYPE")
    assert may("Action: [TYPE:#") == {"1", "12"}
    assert may("Action: [TYPE:#1") >= {"2", " Ada", " "} and "Hello" not in may("Action: [TYPE:#1")
    assert after("Action: [TYPE:#1 Ada").ban == "arg" and after("Action: [TYPE:Hello").ban == "arg" and after("Action: [TYPE:").ban == "arg"


def test_free_text_goes_on_from_the_colon_as_the_model_likes_it():
    assert may("Action: [DONE") >= {":", ":no"}


def test_a_reply_cannot_end_or_open_a_bracket_inside_an_action():
    arg = VOCAB.ban["arg"]
    assert END in arg and {WORDS.index(w) for w in ("[", " [", "[C", "].")} <= set(arg) and WORDS.index("…]") not in arg
    assert END not in VOCAB.ban["text"] and WORDS.index("[C") in VOCAB.ban["text"] and WORDS.index(" [") not in VOCAB.ban["text"]


def test_a_thought_is_free_and_so_is_what_comes_after_an_action():
    assert after("Thought: it is a puzzle").ban == "text"
    assert after("Action: [TYPE:#1 Ada]").ban == "text"
    assert "CLICK" in may("Action: [TYPE:#1 Ada] [")


def test_every_way_through_ends_in_an_action_that_exists():
    """Whatever the model picks, at every step: what comes out is one of the patterns."""
    import random
    import re
    whole = re.compile(r"\[(?:(?:DOUBLE)?CLICK:#(?:1|2|12|123)|MENU:(?:File > New Window|File > New Tab|File > Show Sidebar|File > Show Status Bar|Edit > Neues Fenster…)|DRAG:#\d+ > #\d+|SCROLL:(?:#\d+ )?(?:down|up)"
                       r"|TYPE:.*|DONE:.*|KEYS?:.*)\]", re.DOTALL)
    # Single letters, so that every way can be walked.
    letters = {as_bpe(c): 2000 + n for n, c in enumerate("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")}
    vocab = Vocab({**{as_bpe(w): n for n, w in enumerate(WORDS)}, **letters, **{b: 3000 + k for k, b in enumerate(as_bpe("…"))}, "<end>": END}, [END])
    rnd = random.Random(4)
    for _ in range(400):
        g, out = Guide(PATTERNS), b"Action:"
        g.feed(out)
        for step in range(60):
            n = g.next(vocab)
            if n.kind == "force":
                piece = n.text
            else:
                ids = [*n.ids, *(vocab.starting(n.start) if n.start else [])] if n.kind == "only" else [i for i in vocab.of if i not in set(vocab.ban[n.ban])]
                assert ids, out
                piece = b"]" if step > 40 and n.kind == "ban" else vocab.of[rnd.choice(ids)]
            g.feed(piece)
            out += piece
            if g.tag is None and out.endswith(b"]"):
                break
        text = out.decode(errors="replace").removeprefix("Action: ")
        assert whole.fullmatch(text), text


# ------------------------------------------------------------------ in the engine, with a model of a few numbers
class Toy:
    """A language model whose next word depends on every token before it and on where it stands: a token left out, fed twice or at the
    wrong place changes what follows. Calls: mlx.core."""

    def __init__(self, size):
        import mlx.core as mx

        self.table, self.passes = mx.random.normal((size, size), key=mx.random.key(3)), []

    def __call__(self, ids, cache, position_ids):
        import types

        import mlx.core as mx

        self.passes.append(ids.shape[1])
        rows = []
        for k in range(ids.shape[1]):
            cache[0] = cache[0] * 0.5 + self.table[ids[0, k]] * (1 + 0.1 * position_ids[0, 0, k])
            rows.append(cache[0])
        return types.SimpleNamespace(logits=mx.stack(rows)[None])


class Tokens:
    """The tokenizer of this file's little vocabulary. Calls: nothing."""

    all_special_ids = [END]
    added_tokens_decoder: dict = {}

    def get_vocab(self):
        return {**{as_bpe(w): n for n, w in enumerate(WORDS)}, "<end>": END}

    def decode(self, ids):
        return "".join(WORDS[i] for i in ids if i < len(WORDS))

    def encode(self, text, add_special_tokens=False):
        out = []
        while text:
            n = max((n for n, w in enumerate(WORDS) if text.startswith(w)), key=lambda n: len(WORDS[n]))
            out.append(n)
            text = text[len(WORDS[n]):]
        return out


def engine():
    import mlx.core as mx

    from clack_brain.llm.mlx_engine import MLXEngine

    e = MLXEngine("nowhere")
    e.tokenizer, e.lm, e.eos_ids = Tokens(), Toy(END + 1), {END}
    st = type("State", (), {})()
    st.cache, st.keys, st.next_pos = [mx.zeros((END + 1,))], [], 0
    return e, st


def greedy(e, st, first, steps, penalty, rules=lambda n: None):
    """The engine's loop without the rest of it. Calls: MLXEngine._feed, _step."""
    from clack_brain.llm.engine import GenParams, GenStats

    p, stats, out = GenParams(temperature=0.0, presence_penalty=penalty), GenStats(), []
    logits, seen = None, None
    st.last_logits = e.lm(first, st.cache, POS(1, 0)).logits[:, -1, :]
    st.next_pos, logits = 1, st.last_logits
    for n in range(steps):
        tok, logits, seen = e._step(st, logits, seen, e._make_sampler(p), p, rules(n), stats)
        out.append(tok)
    return out, stats


def POS(n, at):
    import mlx.core as mx

    return mx.broadcast_to(mx.arange(at, at + n), (3, 1, n))


@pytest.mark.parametrize("penalty", [0.0, 1.5])
def test_the_pipelined_loop_writes_what_a_plain_one_writes(penalty):
    mx = pytest.importorskip("mlx.core")
    first = mx.array([[5]])
    e, st = engine()
    got, _ = greedy(e, st, first, 12, penalty)
    e2, st2 = engine()
    logits, want = e2.lm(first, st2.cache, POS(1, 0)).logits[0, -1], []
    for n in range(12):
        lg = logits - penalty * mx.array([1.0 if i in want else 0.0 for i in range(END + 1)])
        want.append(int(mx.argmax(lg)))
        logits = e2.lm(mx.array([[want[-1]]]), st2.cache, POS(1, n + 1)).logits[0, -1]
    assert got == want and st.keys == got and st.next_pos == 13
    assert mx.allclose(st.cache[0], st2.cache[0]).item()  # every token written has been read, and nothing past it


def test_the_model_can_only_write_what_the_guide_allows_and_says_how_much_it_wanted_it():
    mx = pytest.importorskip("mlx.core")
    from clack_brain.llm.guide import Next

    e, st = engine()
    allowed = (WORDS.index("1"), WORDS.index("2"))
    got, stats = greedy(e, st, mx.array([[5]]), 3, 0.0, lambda n: Next("only", ids=allowed))
    assert set(got) <= set(allowed) and len(stats.choices) == 3
    assert all(0 <= kept <= 1 and first >= second and first + second == pytest.approx(1, abs=0.02) for kept, first, second in stats.choices)
    e, st = engine()
    free, _ = greedy(e, st, mx.array([[5]]), 1, 0.0)
    e._guide_vocab().ban["arg"] = [free[0]]  # its favourite is not allowed: the next best comes
    e._masks.clear()
    e2, st2 = engine()
    e2._vocab = e._vocab
    other, stats = greedy(e2, st2, mx.array([[5]]), 1, 0.0, lambda n: Next("ban", ban="arg"))
    assert other != free and not stats.choices


class Wants:
    """A model that wants to write one text, and says so with almost all of its certainty at every token. Calls: mlx.core."""

    def __init__(self, text, second=""):
        self.want, self.second, self.asked = Tokens().encode(text), Tokens().encode(second), []

    def at(self, ids):
        import mlx.core as mx

        lp = [-20.0] * (END + 1)
        for weight, line in ((2.0, self.second), (8.0, self.want)):
            if line[: len(ids)] == ids and len(ids) < len(line):
                lp[line[len(ids)]] = weight
        return mx.array(lp)


def written(want, patterns=PATTERNS, second="") -> str:
    """What comes out of the engine's own _generate for a model that wants `want`. Calls: MLXEngine._generate."""
    import asyncio
    import types

    import mlx.core as mx

    from clack_brain.llm.engine import GenParams
    from clack_brain.llm.mlx_engine import MLXEngine

    e, model = MLXEngine("nowhere"), Wants(want, second)
    e.tokenizer, e.eos_ids = Tokens(), {END}

    class Now:
        async def run(self, fn, prio=0):
            return fn()

    st = types.SimpleNamespace(lock=asyncio.Lock(), cancel=__import__("threading").Event(), cache=[], keys=[], next_pos=0, last_logits=None)
    begun: list[int] = []

    def render(msgs, thinking, tools, prefix):
        begun.extend(Tokens().encode(prefix.removeprefix("Action:")))
        return None

    async def prefill(*a, **k):
        st.last_logits = model.at(begun)[None]
        return st.last_logits

    e.worker, e._render_full, e._prefill, e._add_checkpoint = Now(), render, prefill, lambda st: None
    fed = begun

    def lm(ids, cache, position_ids):
        rows = []
        for k in range(ids.shape[1]):
            fed.append(int(ids[0, k].item()))
            rows.append(model.at(list(fed)))
        return types.SimpleNamespace(logits=mx.stack(rows)[None])

    e.lm = lm

    async def go():
        out = ""
        async for piece in e._generate(st, [], GenParams(temperature=0.0, answer_prefix="Action:", guide=Guide(patterns), max_tokens=30), None, 0):
            out += piece
            if out.endswith("]"):
                break
        return out

    return asyncio.run(go())


@pytest.mark.parametrize("want", [" [CLICK:#12]", " [MENU:File > New Window]", " [TYPE:#1 Ada]", " [DONE:no.]", " [SCROLL:#2 down]", " [DRAG:#1 > #2]"])
def test_what_exists_is_written_as_the_model_wants_it(want):
    pytest.importorskip("mlx.core")
    assert written(want) == want


def test_a_wish_that_is_not_on_the_list_is_not_turned_into_something_else():
    """bench/act_eval.py, mute: it wanted a command "View" does not have, and was led to "View > Reload Page" six times."""
    pytest.importorskip("mlx.core")
    assert written(" [MENU:File > Hello]") == " [MENU:File > Hello]"  # the act loop says there is no such command, and what there is
    assert written(" [MENU:Edit > Tab]") == " [MENU:Edit > Tab]"  # only one way was left there, and it was not this one
    assert written(" [CLICK:Hello]") == " [CLICK:Hello]"
    assert written(" [CLICK:#23]") == " [CLICK:#23]"  # not button 2: the bracket after it was added without asking, and that was pressed
    assert written("Hello", second=" [CLICK:#2]") == " [CLICK:#2]"  # but an action it is, whatever it wants


def test_a_slip_is_put_right():
    """The number it likes a little better is not there; the one it likes almost as much is."""
    mx = pytest.importorskip("mlx.core")
    from clack_brain.llm.guide import Next

    e, st = engine()
    lp = mx.full((1, END + 1), -20.0)
    lp[0, WORDS.index("3")], lp[0, WORDS.index("2")] = 5.0, 4.8
    from clack_brain.llm.engine import GenParams, GenStats

    p, stats = GenParams(temperature=0.0), GenStats()
    tok, *_ = e._step(st, lp, None, e._make_sampler(p), p, Next("only", ids=(WORDS.index("1"), WORDS.index("2"))), stats, True)
    assert WORDS[tok] == "2" and stats.choices[0][0] == pytest.approx(0.45, abs=0.02)


def test_what_is_certain_is_read_in_one_pass():
    mx = pytest.importorskip("mlx.core")
    from clack_brain.llm.engine import GenParams

    p = GenParams(temperature=0.0)
    e, st = engine()
    st.last_logits, st.next_pos = mx.zeros((1, END + 1)), 1
    logits, _ = e._feed(st, [7, 8, 9], None, p)
    e2, st2 = engine()
    for n, t in enumerate((7, 8, 9)):
        plain = e2.lm(mx.array([[t]]), st2.cache, POS(1, n + 1)).logits[0, -1]
    assert mx.allclose(logits[0], plain).item() and e.lm.passes == [3] and st.keys == [7, 8, 9] and st.next_pos == 4
