"""The vision tower in pieces (llm/mlx_engine.py): bit-identical to one call, cancellable between pieces.

A tiny randomly initialized Qwen3-VL vision tower (the class Qwen3.5 uses) stands in for the real one, so
these run without model weights. The real 9B was checked the same way (fixes.md entry 21).
"""

import asyncio

import mlx.core as mx
import numpy as np
import pytest
from PIL import Image

from clack_brain.llm.engine import GenerationCancelled, GenStats, ImagePart
from clack_brain.llm.mlx_engine import (VISION_PIECE_BLOCKS, MLXEngine, _ConvState, vision_begin, vision_blocks,
                                        vision_finish, vision_split_supported)
from clack_brain.mlx_worker import PRIO_PREFILL, MLXWorker


def tiny_tower(depth=6):
    from mlx_vlm.models.qwen3_5.vision import VisionModel
    from mlx_vlm.models.qwen3_vl.config import VisionConfig

    mx.random.seed(0)
    cfg = VisionConfig(model_type="qwen3_5", depth=depth, hidden_size=64, intermediate_size=128, out_hidden_size=96,
                       num_heads=4, patch_size=16, num_position_embeddings=64, deepstack_visual_indexes=[])
    vt = VisionModel(cfg)
    mx.eval(vt.parameters())
    return vt


def inputs(h=8, w=12, seed=1):
    """Pixel values and grid as the image processor gives them: h x w patches of 3 x 2 x 16 x 16."""
    rng = np.random.default_rng(seed)
    pv = rng.standard_normal((h * w, 3 * 2 * 16 * 16)).astype(np.float32)
    return pv, (1, h, w)


def whole(vt, pv, grid):
    f, *_ = vt(mx.array(pv), mx.array([list(grid)]))
    mx.eval(f)
    return f


def in_pieces(vt, pv, grid, every):
    state = vision_begin(vt, mx.array(pv), mx.array([list(grid)]))
    for i0 in range(0, len(vt.blocks), every):
        state = vision_blocks(vt, state, i0, i0 + every)
    return vision_finish(vt, state)


@pytest.mark.parametrize("every", [1, 2, 4, 6])
def test_pieces_give_exactly_the_features_of_one_call(every):
    vt = tiny_tower()
    for seed, (h, w) in enumerate([(8, 12), (6, 4), (10, 10)]):
        pv, grid = inputs(h, w, seed)
        assert mx.array_equal(whole(vt, pv, grid), in_pieces(vt, pv, grid, every)).item()


def test_only_the_qwen3_vl_tower_is_split():
    assert vision_split_supported(tiny_tower())
    assert not vision_split_supported(object())

    from mlx_vlm.models.qwen3_vl.vision import VisionModel

    class Changed(VisionModel):  # a tower with its own forward pass is not mirrored by vision_*
        def __call__(self, hidden_states, grid_thw, **kw):
            return super().__call__(hidden_states, grid_thw, **kw)

    assert not vision_split_supported(Changed(tiny_tower().config))


class Engine(MLXEngine):
    """An MLXEngine with the tiny tower and fixed image inputs; counts the worker jobs it queues."""

    def __init__(self, vt, pv, grid):
        super().__init__("unused", worker=MLXWorker("test-mlx"))
        self.model = type("M", (), {"vision_tower": vt})()
        self._vision_split = True
        self._pv, self._grid = pv, grid
        self.jobs = 0
        self.after_job = None  # called on the worker thread after each job

        submit = self.worker.submit

        def counted(fn, prio=PRIO_PREFILL):
            def job():
                out = fn()
                self.jobs += 1
                if self.after_job:
                    self.after_job(self.jobs)
                return out

            return submit(job, prio)

        self.worker.submit = counted

    def _image_inputs(self, img):
        return self._pv, self._grid


def image(seed=0):
    return ImagePart.from_pil(Image.linear_gradient("L").rotate(seed * 10).convert("RGB"))


def test_engine_reads_an_image_in_pieces_and_caches_it():
    vt = tiny_tower()
    pv, grid = inputs()

    async def go():
        eng = Engine(vt, pv, grid)
        st, img, stats = _ConvState(cache=[]), image(), GenStats()
        feats = await eng._vision_in_pieces(st, img, stats, PRIO_PREFILL)
        jobs = eng.jobs
        again = await eng._vision_in_pieces(st, img, stats, PRIO_PREFILL)  # cached: one job, no tower
        return feats, jobs, again, eng.jobs - jobs, stats, eng

    feats, jobs, again, jobs_again, stats, eng = asyncio.run(go())
    assert mx.array_equal(feats, whole(vt, pv, grid)).item()
    assert jobs == 2 + -(-len(vt.blocks) // VISION_PIECE_BLOCKS)  # begin, the block pieces, finish
    assert again is feats and jobs_again == 1
    assert stats.vision_ms > 0 and len(eng._vision_cache) == 1


def test_a_cancel_between_pieces_stops_the_tower_at_the_next_piece():
    vt = tiny_tower(depth=12)
    pv, grid = inputs()

    async def go():
        eng = Engine(vt, pv, grid)
        st = _ConvState(cache=[])
        eng.after_job = lambda n: st.cancel.set() if n == 2 else None  # cancelled after the first block piece
        with pytest.raises(GenerationCancelled):
            await eng._vision_in_pieces(st, image(), GenStats(), PRIO_PREFILL)
        return eng

    eng = asyncio.run(go())
    assert eng.jobs == 3  # begin, one block piece, then a job that only found the flag set
    assert len(eng._vision_cache) == 0  # half-done features are not kept


def test_without_split_the_engine_falls_back_to_one_job():
    async def go():
        eng = Engine(tiny_tower(), *inputs())
        eng._vision_split = False
        return await eng._vision_in_pieces(_ConvState(cache=[]), image(), GenStats(), PRIO_PREFILL), eng.jobs

    assert asyncio.run(go()) == (None, 0)


def test_the_installed_tower_is_the_one_the_pieces_mirror():
    """Fails after an mlx_vlm update that changes the tower's forward pass: re-run this file's bit-identity tests
    (and the 9B check in fixes.md entry 21), then update QWEN3_VL_VISION_CALL."""
    from clack_brain.llm.mlx_engine import QWEN3_VL_VISION_CALL, vision_call_fingerprint

    assert vision_call_fingerprint() == QWEN3_VL_VISION_CALL


def test_load_check_turns_the_split_off_for_a_changed_tower(monkeypatch):
    from clack_brain.llm import mlx_engine

    eng = MLXEngine("unused", worker=MLXWorker("test-mlx"))
    eng.model = type("M", (), {"vision_tower": tiny_tower()})()
    assert eng._vision_split_check() is True
    monkeypatch.setattr(mlx_engine, "QWEN3_VL_VISION_CALL", "0000000000000000")
    assert eng._vision_split_check() is False  # one job per image, as before
    eng.model = type("M", (), {"vision_tower": object()})()
    monkeypatch.undo()
    assert eng._vision_split_check() is False


# ------------------------------------------------------------- MLXWorker.run_steps


def test_steps_are_separate_jobs_that_urgent_work_cuts_between():
    from clack_brain.mlx_worker import PRIO_AUDIO

    w = MLXWorker("test-steps")
    order = []

    def steps():
        order.append("piece 1")
        w.submit(lambda: order.append("speech"), PRIO_AUDIO)  # arrives while piece 1 runs
        yield
        order.append("piece 2")
        yield
        order.append("piece 3")
        return "features"

    assert asyncio.run(w.run_steps(steps(), PRIO_PREFILL)) == "features"
    assert order == ["piece 1", "speech", "piece 2", "piece 3"]


def test_steps_raise_and_stop_at_the_failing_step():
    w = MLXWorker("test-steps")
    ran = []

    def steps():
        ran.append(1)
        yield
        raise GenerationCancelled()

    with pytest.raises(GenerationCancelled):
        asyncio.run(w.run_steps(steps(), PRIO_PREFILL))
    assert ran == [1]


def test_cancelling_the_awaiting_task_stops_the_steps():
    import time as _time

    w = MLXWorker("test-steps")
    ran, closed = [], []

    def steps():
        try:
            for i in range(50):
                ran.append(i)
                _time.sleep(0.02)  # a piece of work
                yield
        finally:
            closed.append(True)

    async def until(true):
        for _ in range(1000):  # by the event, not by the clock: on a busy Mac the worker gets its turn late
            if true():
                return
            await asyncio.sleep(0.01)

    async def go():
        task = asyncio.ensure_future(w.run_steps(steps(), PRIO_PREFILL))
        await until(lambda: len(ran) >= 2)
        task.cancel()
        at = len(ran)
        with pytest.raises(asyncio.CancelledError):
            await task
        await until(lambda: closed)
        return at

    at = asyncio.run(go())
    assert len(ran) <= at + 2 and closed == [True]  # stopped within a step or two of the cancel, not all 50
