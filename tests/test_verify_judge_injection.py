"""Tests for judge injection into agentic verify() and its preflight.

A tasklist's verify.py declares a ``judge`` parameter (or **kwargs) in its
signature and receives a ``VerifyJudge`` handle:
``verify(expected_outcome, answer, ctx, judge=...)``. The signature is the
single contract — there is no info.json declaration. Tasklists that do not
declare it keep the 3-argument calling convention. Judge usage must fail at
preflight — before any task dispatch — when the judge model is not
configured, detected from the loaded verify signatures.
"""

import asyncio
from types import SimpleNamespace

import pytest

from palace.evaluation.judge_config import JudgeConfig
from palace.judge import Judge, VerifyJudge
from palace.task_types.agentic import AgenticTask
from palace.utils.exceptions import JudgeConfigurationError


def _task(t, verify_fn, custom=None):
    """AgenticTask with an instance-level verify fn, mirroring the orchestrator.

    The orchestrator assigns ``task._verify_fn = ...`` on the instance; a
    class-level assignment would make the function a bound method and inject
    the task as an extra argument.
    """
    task = AgenticTask.__new__(AgenticTask)
    task.id = t
    task.custom_fields = custom or {}
    task._verify_fn = verify_fn
    task._tasklist_path = None
    return task


class _StubEnv:
    async def exec(self, command):
        return SimpleNamespace(exit_code=0, stdout="", stderr="")

    async def read(self, path):
        return b""

    async def write(self, path, data):
        return


# ---------------------------------------------------------------------------
# injection: signature detection
# ---------------------------------------------------------------------------


class TestVerifyJudgeDetection:
    def test_explicit_judge_param_detected(self):
        async def verify(expected, answer, ctx, judge=None):
            return judge is not None

        assert AgenticTask._verify_fn_wants_judge(verify) is True

    def test_kwargs_param_detected(self):
        async def verify(expected, answer, ctx, **kwargs):
            return True

        assert AgenticTask._verify_fn_wants_judge(verify) is True

    def test_plain_three_arg_signature_not_detected(self):
        async def verify(expected, answer, ctx):
            return True

        assert AgenticTask._verify_fn_wants_judge(verify) is False

    def test_sync_signature_detected(self):
        def verify(expected, answer, ctx, judge=None):
            return judge is not None

        assert AgenticTask._verify_fn_wants_judge(verify) is True

    def test_builtin_falls_back_to_false(self):
        assert AgenticTask._verify_fn_wants_judge(print) is False


# ---------------------------------------------------------------------------
# injection: call sites
# ---------------------------------------------------------------------------


class TestVerifyInjection:
    def test_judge_passed_when_signature_declares_it(self, monkeypatch):
        received = {}

        async def verify(expected, answer, ctx, judge=None):
            received["judge"] = judge
            return {"is_correct": True, "reasoning": "ok"}

        monkeypatch.setattr("palace.judge.Judge.__init__", lambda self, **k: None)
        task = _task("t1", verify)
        vr = asyncio.run(task.verify("a", env=_StubEnv(), judge_config=JudgeConfig()))

        assert type(received["judge"]) is VerifyJudge
        assert not isinstance(received["judge"], Judge)
        assert vr.is_correct is True

    def test_wrapper_exposes_only_judge(self, monkeypatch):
        """The tasklist-facing surface is exactly one method: judge()."""
        monkeypatch.setattr("palace.judge.Judge.__init__", lambda self, **k: None)
        wrapper = VerifyJudge(Judge(judge_model="m"))
        assert [name for name in dir(wrapper) if not name.startswith("_")] == ["judge"]

    def test_wrapper_requires_a_judge(self):
        with pytest.raises(TypeError):
            VerifyJudge(None)

    def test_judge_not_passed_for_three_arg_signature(self, monkeypatch):
        """Legacy 3-argument verify.py never receives (or triggers) a judge."""
        calls = []
        constructed = []

        async def verify(expected, answer, ctx):
            calls.append(1)
            return {"is_correct": True, "reasoning": "ok"}

        monkeypatch.setattr(
            "palace.judge.Judge.__init__", lambda self, **k: constructed.append(k) or None
        )
        task = _task("t1", verify)
        vr = asyncio.run(task.verify("a", env=_StubEnv(), judge_config=JudgeConfig()))

        assert calls == [1]  # called once, no TypeError from unexpected kwarg
        assert constructed == []  # no Judge built for a judge-free verify
        assert vr.is_correct is True

    def test_uninspectable_verify_never_receives_judge(self):
        """A callable whose signature cannot be inspected (e.g. a builtin)
        gets no judge keyword — the fallback is "no judge", never a guess.
        print() would raise TypeError if a judge kwarg were passed."""
        task = _task("t1", print)
        vr = asyncio.run(task.verify("a", env=_StubEnv()))
        assert vr.is_correct is False
        assert "Unexpected verify result" in vr.reasoning

    def test_judge_kwarg_reaches_kwargs_collector(self, monkeypatch):
        received = {}

        async def verify(expected, answer, ctx, **kwargs):
            received.update(kwargs)
            return {"is_correct": True, "reasoning": "ok"}

        monkeypatch.setattr("palace.judge.Judge.__init__", lambda self, **k: None)
        task = _task("t1", verify)
        asyncio.run(task.verify("a", env=_StubEnv(), judge_config=JudgeConfig()))

        assert isinstance(received.get("judge"), VerifyJudge)

    def test_judge_config_error_is_fatal_not_incorrect(self, monkeypatch):
        """Judge construction failure (FatalEvaluationError) propagates instead
        of grading the model incorrect — same semantics as the QA preflight."""

        async def verify(expected, answer, ctx, judge=None):
            return {"is_correct": True, "reasoning": "ok"}

        def _boom(self, **k):
            raise JudgeConfigurationError("judge_model is required but not set")

        monkeypatch.setattr("palace.judge.Judge.__init__", _boom)
        task = _task("t1", verify)
        with pytest.raises(JudgeConfigurationError):
            asyncio.run(task.verify("a", env=_StubEnv(), judge_config=JudgeConfig()))


# ---------------------------------------------------------------------------
# preflight: Agentic tasklists
# ---------------------------------------------------------------------------


class _StubAgent:
    """Minimal agent stand-in so evaluate_async reaches the preflight."""

    name = "stub"

    async def on_tasklist_start(self, tasklist_path, tasklist_info):
        return

    async def on_tasklist_end(self):
        return


def _agentic_tasklist(tmp_path, verify_py=None, info_extra=""):
    (tmp_path / "info.json").write_text(
        '{"task_type": "Agentic", "tasks_path": "tasks.json"' + info_extra + "}"
    )
    (tmp_path / "tasks.json").write_text("[]")
    if verify_py is not None:
        env_dir = tmp_path / "environment"
        env_dir.mkdir()
        (env_dir / "verify.py").write_text(verify_py)
    return tmp_path


def _run_eval(tmp_path, monkeypatch):
    from palace.evaluation.orchestrator import Evaluation

    monkeypatch.setattr("palace.evaluation.orchestrator.resolve_local_path", lambda t: tmp_path)
    monkeypatch.setattr("palace.evaluation.orchestrator.get_judge_model", lambda: None)
    monkeypatch.setattr("palace.evaluation.orchestrator.get_judge_url", lambda: None)
    monkeypatch.setattr(Evaluation, "_create_agent", lambda self, model, ttype, extra_params=None: _StubAgent())

    ev = Evaluation(judge_config=JudgeConfig())
    try:
        asyncio.run(ev.evaluate_async("m", "some-tasklist"))
    except JudgeConfigurationError:
        return "judge_config_error"
    except Exception:
        return "other_error"
    return "completed"


class TestAgenticJudgePreflight:
    def test_declared_verify_judge_is_ignored(self, monkeypatch, tmp_path):
        """The info.json "verify_judge" flag no longer exists: a declaration
        alone must not enable judge handling — only the verify signature does."""
        _agentic_tasklist(tmp_path, info_extra=', "verify_judge": true')
        assert _run_eval(tmp_path, monkeypatch) != "judge_config_error"

    def test_judge_signature_fails_fast(self, monkeypatch, tmp_path):
        """verify() accepting `judge` triggers preflight with no other signal."""
        _agentic_tasklist(
            tmp_path,
            verify_py="async def verify(expected_outcome, answer, ctx, judge=None):\n"
            "    return {'is_correct': True, 'reasoning': 'ok'}\n",
        )
        assert _run_eval(tmp_path, monkeypatch) == "judge_config_error"

    def test_kwargs_signature_fails_fast(self, monkeypatch, tmp_path):
        _agentic_tasklist(
            tmp_path,
            verify_py="async def verify(expected_outcome, answer, ctx, **kwargs):\n"
            "    return {'is_correct': True, 'reasoning': 'ok'}\n",
        )
        assert _run_eval(tmp_path, monkeypatch) == "judge_config_error"

    def test_plain_verify_no_preflight(self, monkeypatch, tmp_path):
        """Legacy 3-arg verify.py → no judge preflight."""
        _agentic_tasklist(
            tmp_path,
            verify_py="async def verify(expected_outcome, answer, ctx):\n"
            "    return {'is_correct': True, 'reasoning': 'ok'}\n",
        )
        assert _run_eval(tmp_path, monkeypatch) != "judge_config_error"

    def test_uninspectable_verify_no_preflight(self, monkeypatch, tmp_path):
        """A verify whose signature cannot be inspected is treated as
        judge-free, not as hidden judge usage."""
        _agentic_tasklist(tmp_path, verify_py="verify = print\n")
        assert _run_eval(tmp_path, monkeypatch) != "judge_config_error"

    def test_configured_judge_passes_preflight(self, monkeypatch, tmp_path):
        """With model+URL set, a judge-declaring tasklist gets past preflight."""
        _agentic_tasklist(
            tmp_path,
            verify_py="async def verify(expected_outcome, answer, ctx, judge=None):\n"
            "    return {'is_correct': True, 'reasoning': 'ok'}\n",
        )
        from palace.evaluation.orchestrator import Evaluation

        monkeypatch.setattr("palace.evaluation.orchestrator.resolve_local_path", lambda t: tmp_path)
        monkeypatch.setattr(Evaluation, "_create_agent", lambda self, model, ttype, extra_params=None: _StubAgent())

        ev = Evaluation(judge_config=JudgeConfig(model="judge-x", url="http://judge.test"))
        asyncio.run(ev.evaluate_async("m", "some-tasklist"))  # must not raise JudgeConfigurationError


# ---------------------------------------------------------------------------
# end-to-end: verify.py using the injected judge
# ---------------------------------------------------------------------------


class TestEndToEndJudgeUsage:
    def test_verify_py_receives_working_judge(self, monkeypatch, tmp_path):
        """A verify() that calls judge.judge() gets parsed output + token stats.

        Uses a real Judge behind the VerifyJudge handle with a stubbed API
        model — exercises the full construction path (config resolution,
        validate) except the wire.
        """
        async def fake_generate(self, conversation):
            # Assert the judge skipped the empty system message
            assert all(m["role"] != "system" or m["content"] for m in conversation)
            return (
                "<verdict>Correct</verdict><reasoning>state matches</reasoning>",
                {"input_tokens": 11, "output_tokens": 7, "compute_seconds": 0.3},
            )

        from palace.models.api_model import APIModel

        monkeypatch.setattr(APIModel, "generate", fake_generate)

        async def verify(expected_outcome, answer, ctx, judge=None):
            assert type(judge) is VerifyJudge
            result, stats = await judge.judge(
                f"Assess: {expected_outcome['criterion']}.\nANSWER: {answer}",
                output_keywords=["verdict", "reasoning"],
            )
            return {
                "is_correct": result.get("verdict") == "Correct",
                "reasoning": result.get("reasoning"),
                "metrics": {"judge": stats},
            }

        task = _task(
            "t1",
            verify,
            custom={"expected_outcome": {"criterion": "db-state"}},
        )
        # agentic.py resolves the model via palace.utils.constants; judge.py
        # binds get_judge_url at import time — patch each where it's looked up
        monkeypatch.setattr("palace.utils.constants.get_judge_model", lambda: "judge-x")
        monkeypatch.setattr("palace.judge.get_judge_url", lambda: "http://judge.test")

        vr = asyncio.run(task.verify("final answer", env=_StubEnv(), judge_config=JudgeConfig()))

        assert vr.is_correct is True
        assert vr.reasoning == "state matches"
        judge_stats = vr.metrics["judge"]
        assert judge_stats["input_tokens"] == 11
        assert judge_stats["output_tokens"] == 7

    def test_missing_judge_config_surfaces_as_verify_error(self, monkeypatch, tmp_path):
        """Unconfigured judge + declaring verify → JudgeConfigurationError
        propagates out of verify() (FatalEvaluationError) — it is NOT recorded
        as an incorrect answer."""

        async def verify(expected_outcome, answer, ctx, judge=None):
            result, stats = await judge.judge("p")
            return {"is_correct": True, "reasoning": "ok"}

        monkeypatch.delenv("JUDGE_MODEL", raising=False)
        monkeypatch.delenv("JUDGE_API_URL", raising=False)
        monkeypatch.setattr("palace.utils.constants.get_judge_model", lambda: None)
        monkeypatch.setattr("palace.judge.get_judge_url", lambda: None)

        task = _task("t1", verify)
        with pytest.raises(JudgeConfigurationError):
            asyncio.run(task.verify("a", env=_StubEnv(), judge_config=JudgeConfig()))
