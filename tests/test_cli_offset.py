"""Tests for --offset CLI wiring in `palace run`.

The flag was dropped from the legacy entrypoint in 1.4.0 and restored in
src/palace/cli/run.py; these tests pin the restoration so it cannot be
silently lost again. Parsing behaviour (IntRange(min=0), default 0) and
forwarding to Evaluation(task_offset=...) are both covered.
"""

from unittest.mock import patch

import pytest
from click.testing import CliRunner

import palace.evaluation as evaluation_pkg
from palace.cli.run import run


class _RecordingEvaluation:
    """Stand-in for Evaluation: records constructor kwargs, does nothing."""

    last_kwargs: dict

    def __init__(self, **kwargs):
        _RecordingEvaluation.last_kwargs = kwargs

    def evaluate_all(self, *args, **kwargs):
        pass


@pytest.fixture()
def invoke_run(monkeypatch):
    """Run the CLI with network/config/download side effects patched out."""
    monkeypatch.setattr(evaluation_pkg, "Evaluation", _RecordingEvaluation)
    monkeypatch.setattr("palace.cli.run.is_downloaded", lambda name: True)
    monkeypatch.setattr(
        "palace.cli.run.get_config_value",
        lambda key: {"url": "http://localhost/v1"}.get(key),
    )
    runner = CliRunner()
    return runner


def _invoke(runner, *args):
    return runner.invoke(run, ["BENCH", "-m", "mdl", "-y", *args])


class TestOffsetParsing:
    def test_negative_offset_rejected(self, invoke_run):
        result = _invoke(invoke_run, "--offset", "-3")
        assert result.exit_code != 0
        assert "--offset" in result.output

    def test_zero_and_positive_accepted(self, invoke_run):
        for value in ("0", "80"):
            result = _invoke(invoke_run, "--offset", value)
            assert result.exit_code == 0, result.output


class TestOffsetForwarding:
    def test_offset_forwarded_to_evaluation(self, invoke_run):
        result = _invoke(invoke_run, "--offset", "80", "-l", "5")
        assert result.exit_code == 0, result.output
        assert _RecordingEvaluation.last_kwargs["task_offset"] == 80
        assert _RecordingEvaluation.last_kwargs["task_limit"] == 5

    def test_default_offset_is_zero(self, invoke_run):
        result = _invoke(invoke_run)
        assert result.exit_code == 0, result.output
        assert _RecordingEvaluation.last_kwargs["task_offset"] == 0
