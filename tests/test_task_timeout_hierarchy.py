"""Tests for the per-task timeout hierarchy.

Job-1361 regression class: the dispatch-level task budget (task_timeout in
dispatch.py) fired *before* the agent's internal graceful timeout
(VivariumAgent.timeout_seconds), so tasks over ~2h10m were killed by
asyncio.wait_for with a bare TimeoutError — no AgentResult, no metrics,
no skip_reason detail. The dispatch budget must sit ABOVE the agent
timeout so the graceful path (AgentResult(outcome="error",
reason="timeout") with token/step metrics preserved) wins the race.
"""

import asyncio
import inspect
from types import SimpleNamespace

import httpx
import pytest

from palace.agents.vivarium_agent import VivariumAgent
from palace.evaluation.dispatch import dispatch_tasks
from palace.utils.infra_errors import is_infra_error

AGENT_TIMEOUT = inspect.signature(VivariumAgent.__init__).parameters["timeout_seconds"].default
DISPATCH_TIMEOUT = inspect.signature(dispatch_tasks).parameters["task_timeout"].default


class TestTimeoutHierarchy:
    def test_dispatch_budget_exceeds_agent_timeout(self):
        """Dispatch must allow headroom above the agent's graceful timeout."""
        assert AGENT_TIMEOUT < DISPATCH_TIMEOUT, (
            f"agent timeout ({AGENT_TIMEOUT}s) must be below dispatch "
            f"task_timeout ({DISPATCH_TIMEOUT}s) so graceful agent timeout "
            "fires first and preserves metrics"
        )

    def test_agent_default_is_three_hours(self):
        assert AGENT_TIMEOUT == 10800  # 3h

    def test_dispatch_default_is_12600(self):
        """3.5h dispatch ceiling: 3h agent + headroom for seed/swap/verify."""
        assert DISPATCH_TIMEOUT == 12600

    @pytest.mark.asyncio
    async def test_asyncio_timeout_is_infra(self):
        """A dispatch-level timeout is classified as infra (skipped, not wrong)."""
        assert is_infra_error(TimeoutError())


class TestTimeoutMetricsPreserved:
    """The graceful agent timeout returns the last observed run metrics.

    Doc contract (docs/task-types/agentic.md): the agent-timeout error result
    carries token/step metrics. Regression guard for the bare return that
    contradicted the doc, docstring, and dispatch comment.
    """

    def _make_agent(self):
        agent = VivariumAgent.__new__(VivariumAgent)
        agent._timeout = 10800
        agent.verbose = False
        agent._trace_dir = None
        agent._trace_file = None
        agent._envs = {"t1": object()}
        agent._client = None
        agent._url = "http://x"
        agent._token = None
        agent._name = "m"
        agent._extra_params = None
        agent._harness = "omp"
        agent._max_steps = 1000
        agent._prepare_attachments = None
        return agent

    @pytest.mark.asyncio
    async def test_timeout_result_carries_last_observed_metrics(self, monkeypatch):
        agent = self._make_agent()
        calls = {"time": 0}

        def fake_time():
            # call 1: deadline = 0 + 10830; call 2: enter loop; call 3: past deadline
            calls["time"] += 1
            return 0.0 if calls["time"] <= 2 else 99999.0

        def fake_metrics(n):
            return SimpleNamespace(
                steps_completed=n,
                tool_calls_completed=n,
                input_tokens=100,
                output_tokens=200,
                elapsed_seconds=300.0,
            )

        class FakeData:
            status = "running"  # never completes → deadline branch

            def __init__(self):
                self.metrics = fake_metrics(7)
                self.trace = []

        polls = {"n": 0}

        async def fake_get_run(run_id):
            polls["n"] += 1
            return FakeData()

        async def fake_run(*args, **kwargs):
            return SimpleNamespace(id="run-1")

        async def fake_sleep(_):
            pass

        monkeypatch.setattr(asyncio, "get_event_loop", lambda: SimpleNamespace(time=fake_time))
        monkeypatch.setattr(asyncio, "sleep", fake_sleep)
        monkeypatch.setattr(agent, "_client", SimpleNamespace(run=fake_run, get_run=fake_get_run))

        result = await agent.run(prompt="p", task_id="t1")

        assert result.outcome == "error"
        assert result.reason == "timeout"
        assert result.metrics == {
            "steps": 7,
            "tool_calls": 7,
            "input_tokens": 100,
            "output_tokens": 200,
            "compute_seconds": 300.0,
        }
        assert polls["n"] == 1

    @pytest.mark.asyncio
    async def test_timeout_before_any_successful_poll_has_no_metrics(self, monkeypatch):
        """Deadline elapsed before the first poll: no data observed, no metrics.

        Defensive-only path in production: sustained poll failures abort with
        reason="vivarium_unreachable" (consecutive_failures > 15) long before
        the deadline, so the graceful-timeout branch sees data=None only when
        the deadline has already elapsed before the first poll.
        """
        agent = self._make_agent()
        calls = {"time": 0}

        def fake_time():
            # call 1: deadline = 0 + 10830; call 2: enter loop; call 3: past deadline
            calls["time"] += 1
            return 0.0 if calls["time"] <= 2 else 99999.0

        async def fake_run(*args, **kwargs):
            return SimpleNamespace(id="run-1")

        async def fake_sleep(_):
            pass

        monkeypatch.setattr(asyncio, "get_event_loop", lambda: SimpleNamespace(time=fake_time))
        monkeypatch.setattr(asyncio, "sleep", fake_sleep)

        async def failing_get_run(run_id):
            raise httpx.ConnectError("")

        polls = {"n": 0}

        async def counting_failing_get_run(run_id):
            polls["n"] += 1
            raise httpx.ConnectError("")

        monkeypatch.setattr(agent, "_client", SimpleNamespace(run=fake_run, get_run=counting_failing_get_run))

        result = await agent.run(prompt="p", task_id="t1")

        assert result.outcome == "error"
        assert result.reason == "timeout"
        assert result.metrics is None
        # One poll attempt happens before the deadline check fails; the
        # ConnectError is transient so the result is timeout, not unreachable.
        assert polls["n"] == 1

    @pytest.mark.asyncio
    async def test_sustained_poll_failures_abort_as_unreachable(self, monkeypatch):
        """More than 15 consecutive failed polls abort before the deadline.

        Production behaviour for sustained transient poll failures is
        reason="vivarium_unreachable", not the graceful-timeout branch.
        """
        agent = self._make_agent()
        calls = {"time": 0}

        def fake_time():
            calls["time"] += 1
            return 0.0  # deadline never elapses

        async def fake_run(*args, **kwargs):
            return SimpleNamespace(id="run-1")

        async def fake_sleep(_):
            pass

        monkeypatch.setattr(asyncio, "get_event_loop", lambda: SimpleNamespace(time=fake_time))
        monkeypatch.setattr(asyncio, "sleep", fake_sleep)

        async def failing_get_run(run_id):
            raise httpx.ConnectError("")

        monkeypatch.setattr(agent, "_client", SimpleNamespace(run=fake_run, get_run=failing_get_run))

        result = await agent.run(prompt="p", task_id="t1")

        assert result.outcome == "error"
        assert result.reason == "vivarium_unreachable"
        assert result.metrics is None
