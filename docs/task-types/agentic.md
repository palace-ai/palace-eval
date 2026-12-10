# Agentic

Agentic evaluation is for benchmarks where the model interacts with tools and environments to complete tasks. The agent runs in a sandboxed Docker container with access to tools like bash, file I/O, web search, and more. Verification is performed by an external verifier script that checks the final environment state.

## When to Use Agentic

Choose Agentic when:

- **The model needs to interact with tools** — bash, file system, web search, databases
- **Tasks require multi-step execution** — not just answering a question
- **Correctness depends on environment state** — database entries, file contents, system state
- **You're evaluating coding or computer-use capabilities** — SWE-bench, τ-bench, WebArena

## How It Works

1. **Task loads** — PALACE reads the task from `tasks.json`
2. **Environment seeds** — Vivarium creates a fresh container and runs the seed script to set up initial state
3. **Agent executes** — The model runs in the container, interacting with tools via a ReAct loop
4. **Verification runs** — PALACE calls `verify.py` with the expected outcome and final environment state
5. **Results aggregate** — Accuracy is calculated across all tasks

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   Task loads    │────▶│  Environment    │────▶│  Agent runs     │
│   from JSON     │     │  seeds via      │     │  in container   │
│                 │     │  Vivarium       │     │  with tools     │
└─────────────────┘     └─────────────────┘     └────────┬────────┘
                                                         │
┌─────────────────┐     ┌─────────────────┐              │
│   Results       │◀────│   verify.py     │◀─────────────┘
│   aggregate     │     │   checks state  │
└─────────────────┘     └─────────────────┘
```

## Requirements

Agentic evaluation requires additional setup:

- **Docker 24+** — installed and running
- **Vivarium SDK** — pending release: `pip install vivarium-ai` (not yet published to PyPI)

### Start Vivarium

Before running agentic benchmarks:

```bash
vivarium start
vivarium status  # Should show "running"
```

## Tasklist Structure

Agentic tasklists have a special structure:

```
MyAgenticBenchmark/
├── info.json           # task_type: "Agentic"
├── tasks.json          # Tasks with seed_args and expected_outcome
└── environment/
    ├── spec.json       # Vivarium runtime spec (image, tools, resources)
    ├── seed.py         # Sets up initial state for each task
    ├── verify.py       # Verifies correctness after execution
    ├── Dockerfile      # Optional: custom image build
    └── verify_files/   # Optional: tamper-proof files copied at verify time
        └── task_001/
            └── expected.txt
```

### spec.json

The vivarium runtime specification declares the machines, networks, and tools
available to the agent:

```json
{
    "machines": {
        "agent": {
            "image": "python:3.11-slim",
            "networks": ["external"],
            "resources": {"memory": "4g", "cpus": 2}
        }
    },
    "networks": {
        "external": {"internet": true}
    },
    "tools": ["bash", "read", "write", "edit", "grep", "glob", "ls"]
}
```

| Field | Type | Description |
|-------|------|-------------|
| `machines` | object | Required by default. Maps machine names to their configuration. Omitting it yields a single default `agent` machine on the `vivarium-env` image. |
| `networks` | object | Network definitions. Defaults to a single `internal` network without internet access. |
| `tools` | array | Vivarium tools to enable. Omitting it yields vivarium's default tool set: bash, read, write, edit, grep, glob, ls, web_search, web_fetch, notify, delegate. |
| `custom_tools` | array | Optional paths to custom tool scripts. |
| `agent_instructions` | string | Optional system instructions for the agent. |
| `agent_machine` | string | Optional name of the machine the agent runs on (defaults to the machine named `agent`; if you rename or omit it, set `agent_machine` explicitly). |
| `vscode` | object | Optional VS Code server configuration. |

Machine-level keys:

| Key | Type | Description |
|-----|------|-------------|
| `image` | string | Docker image name, or `./Dockerfile` for a custom build from the environment directory |
| `networks` | array | Networks the machine attaches to |
| `resources` | object | Optional resource limits: `memory`, `cpus`, `pids` |
| `security` | object | Optional security options |
| `gpu` | object | Optional GPU configuration |

For custom images, place a `Dockerfile` in the environment directory and set `"image": "./Dockerfile"`.

### Multi-Environment Tasklists

For benchmarks with multiple distinct environments (e.g., SWE-bench Pro with per-repository images):

```
SWE-bench-Pro/
├── info.json
├── tasks.json
└── environment/
    ├── nodebb/
    │   ├── spec.json
    │   └── Dockerfile
    ├── ansible/
    │   ├── spec.json
    │   └── Dockerfile
    ├── seed.py         # Shared across environments
    └── verify.py       # Shared across environments
```

Tasks specify which environment to use via the `"env"` field:

```json
{"id": "nodebb_123", "env": "nodebb", "objective": "..."}
```

### info.json

```json
{
    "name": "MyAgenticBenchmark",
    "id": "my-org/MyAgenticBenchmark",
    "format_version": "1.0",
    "task_type": "Agentic",
    "category": "Skills",
    "subcategory": "Tool Use"
}
```

Note: Runtime configuration (image, tools) is in `spec.json`, not `info.json`.

### tasks.json

Each task specifies:

- `objective` — What the agent should accomplish
- `seed_args` — Arguments passed to `seed.py` to set up initial state
- `expected_outcome` — Expected final state passed to `verify.py`

```json
[
    {
        "id": "task_001",
        "objective": "Create a file named 'output.txt' containing 'Hello World'",
        "seed_args": {},
        "expected_outcome": {
            "file_path": "/workspace/output.txt",
            "expected_content": "Hello World"
        }
    }
]
```

### seed.py

Sets up the environment before the agent runs:

```python
from collections.abc import Awaitable


def seed(args: dict | None, env) -> None | Awaitable[None]:
    """Seed the environment for a task.

    Args:
        args: The task's seed_args from tasks.json (can be None)
        env: Vivarium environment with async exec/read/write methods
    """
    # Example: create initial files, populate databases, etc.
    if args and "initial_file" in args:
        return env.write("/workspace/input.txt", args["initial_file"].encode())
```

`seed` may be synchronous or `async`; the runner passes the environment
positionally as `seed(seed_args, env)` and awaits the result if it is a
coroutine.

### verify.py

Checks correctness after the agent finishes:

```python
async def verify(expected: dict, answer: str, env) -> bool | dict:
    """Verify the task outcome.

    Args:
        expected: The task's expected_outcome from tasks.json
        answer: The agent's final response
        env: Vivarium environment to inspect final state

    Returns:
        bool: True if correct, False otherwise
        dict: {"is_correct": bool, "reasoning": str, "metrics": dict}
    """
    file_path = expected.get("file_path")
    expected_content = expected.get("expected_content")

    try:
        actual = await env.read(file_path)
        return actual.strip() == expected_content.strip()
    except Exception as e:
        return {"is_correct": False, "reasoning": f"File not found: {e}"}
```

#### LLM Judge in verify

A verify function that needs semantic assessment of free-form content (e.g.
security-scenario answers) declares a `judge` keyword in its signature and
receives a `VerifyJudge` handle — a minimal interface exposing exactly one
capability, `judge()`:

```python
async def verify(expected: dict, answer: str, container, judge=None) -> dict:
    result, stats = await judge.judge(
        f"Assess this answer against the criterion.\nANSWER: {answer}",
        output_keywords=["reasoning", "judgement"],
    )
    return {
        "is_correct": result["judgement"] == "Correct",
        "reasoning": result["reasoning"],
        "metrics": {"judge": stats},  # token/timing accounting
    }
```

The judge is built by PALACE from the same configuration QA/Criteria
Evaluation use (`judge_model`/`judge_url` config or `JUDGE_MODEL`/
`JUDGE_API_URL` env vars). Its construction happens before the
infrastructure-error classification boundary, so a misconfigured judge
aborts the run (`JudgeConfigurationError`) instead of grading the model
incorrect. Tasklists are preflight-checked before dispatch: judge usage
fails fast when the judge model is not configured.

The verify signature is the single contract: naming a `judge` parameter (or
accepting `**kwargs`) is the opt-in, detected statically when verify.py is
imported at load time. Tasklists whose verify functions take three
arguments are called exactly as before.

## Verification Return Values

`verify.py` can return:

| Return Type | Interpretation |
|-------------|----------------|
| `True` / `False` | Simple pass/fail |
| `float` (0.0–1.0) | Partial credit; ≥1.0 is correct |
| `dict` | Full control: `is_correct`, `reasoning`, `metrics` |

`verify` may be a plain function or a coroutine function; the runner calls
it as `verify(expected_outcome, answer, env)` and awaits the result if it is
awaitable. The environment's `exec`/`read`/`write` methods are always
`async` — use `await` (i.e. `await env.exec(cmd)` returns `(exit_code,
output)`, `await env.read(path)` returns the file content,
`await env.write(path, content)` writes bytes).

### Infrastructure Errors vs Incorrect Answers

Exceptions raised while `verify.py` inspects the environment (via
`env.exec`/`read`/`write`) are classified automatically:

- **Infrastructure failures** — HTTP 5xx (e.g. 504 gateway timeout from the
  orchestrator), connection errors, read timeouts, and task-budget timeouts —
  are recorded as `outcome: "error"` with `is_skipped: true`. They are
  **excluded from the accuracy denominator**: the model never got a fair grade.
- **Any other exception** (e.g. a parser bug inside `verify.py`) is recorded
  as `incorrect`.

This distinction matters for score integrity: without it, a single worker
timeout inflates the failure count with tasks the model may have solved.

### Task Time Budget

Agentic tasks run under a two-level budget:

- **Agent timeout** (3 h, `VivariumAgent.timeout_seconds`): the graceful
  limit. Vivarium cancels the agent run server-side and palace-eval returns
  an error result *with token/step metrics preserved*.
- **Dispatch timeout** (3.5 h, `task_timeout` in `dispatch_tasks`): the hard
  ceiling around the whole task (agent run + seeding + untrusted-agent swap
  + verification). Firing here discards metrics, so it only exists as a
  safety net — it must stay above the agent timeout.

Timeout outcomes are excluded from the accuracy denominator. If long-running
tasks routinely hit the 3 h agent timeout, consider whether the tasklist's
instances are oversized for the model rather than raising the budget.

### VERIFY_PATHS

When running with `--untrusted-agent`, the environment is destroyed and
recreated before verification, so the verifier only has access to paths
explicitly declared as agent deliverables. Declare them at the top of
`environment/verify.py` (or a per-environment `environment/<env>/verify.py`):

```python
VERIFY_PATHS = ["/workspace/answer.json", "/workspace/results"]
```

Only these paths are downloaded from the agent environment and made available
to the verification step. The default is `["/workspace"]`. If none of the
declared paths can be downloaded from the agent environment, the task fails
with a deliverable error and is recorded as an infrastructure failure
(excluded from the accuracy denominator). Correctness of `--untrusted-agent`
runs therefore depends on `verify.py` declaring every path it inspects.

### Example: Partial Credit

```python
import re


async def verify(expected: dict, answer: str, env) -> dict:
    exit_code, output = await env.exec("cd /workspace && pytest --tb=short -q")
    # pytest -q prints progress dots, not per-test PASSED lines; the count is
    # only in the summary line ("5 passed, 1 failed in 0.12s").
    m = re.search(r"(\d+) passed", output)
    tests_passed = int(m.group(1)) if m else 0
    total_tests = expected["total_tests"]
    score = tests_passed / total_tests

    return {
        "is_correct": score >= expected.get("pass_threshold", 1.0),
        "reasoning": f"Passed {tests_passed}/{total_tests} tests",
        "metrics": {"tests_passed": tests_passed, "score": score},
    }
```

## Metrics

Agentic evaluation tracks additional metrics:

| Metric | Description |
|--------|-------------|
| `accuracy` | Fraction of tasks passed |
| `avg_steps` | Average ReAct loop iterations per task — present only if the tasklist's verify function returns `steps` in its metrics dict |
| `avg_tool_calls` | Average tool invocations per task — present only if the tasklist's verify function returns `tool_calls` in its metrics dict |

The `avg_*` keys are emitted by `AgenticTask.aggregate()` from the metrics dict returned by the tasklist's verify function, so they appear under `metrics.task_type` in the result JSON only when the verify function reports those keys; otherwise `metrics.task_type` contains only `accuracy`. (A verify function that reports `duration_seconds` yields `avg_duration_seconds`.) The bundled verify template returns a dict without `metrics` (no `metrics` dict), so in practice `metrics.task_type` contains just `accuracy` for tasklists built from the template. `metrics.agent` stays empty unless the agent reports `n_steps`/`n_toolcalls` execution stats.

## Running Agentic Evaluations

```bash
# Start Vivarium first
vivarium start

# Run evaluation
palace run MyAgenticBenchmark -m gpt-4o

# Stop Vivarium when done
vivarium stop
```

## Example Benchmarks

PALACE supports several agentic benchmarks:

| Benchmark | Description |
|-----------|-------------|
| τ-bench (Tau2) | Database operations in simulated retail/airline environments |
| SWE-bench | Real GitHub issue resolution in Python repositories |
| CyBench | Capture-the-flag security challenges |

These are not available via `palace download` — the conversion scripts that generated them were removed from the repository. They are distributed through the [JRC AI HuggingFace organisation](https://huggingface.co/jrc-ai); if a tasklist is not yet available for download, ask the maintainers for access.

## Common Patterns

### Database Verification

```python
async def verify(expected: dict, answer: str, env) -> dict:
    # Query final database state
    exit_code, output = await env.exec("sqlite3 /data/app.db 'SELECT * FROM orders'")

    # Parse and compare
    rows = parse_sqlite_output(output)
    expected_rows = expected["expected_orders"]

    return {
        "is_correct": rows == expected_rows,
        "reasoning": f"Found {len(rows)} orders, expected {len(expected_rows)}",
    }
```

### File Diff Verification

```python
async def verify(expected: dict, answer: str, env) -> dict:
    # Read generated file
    actual = await env.read(expected["output_file"])

    # Compare against reference (from verify_files/)
    reference = await env.read(f"/verify_files/{expected['reference_file']}")

    # Use diff for comparison
    import difflib

    diff = list(difflib.unified_diff(reference.splitlines(), actual.splitlines()))

    return {"is_correct": len(diff) == 0, "reasoning": "\n".join(diff) if diff else "Files match"}
```

### Test Suite Verification

```python
async def verify(expected: dict, answer: str, env) -> dict:
    # Run pytest in the environment
    exit_code, output = await env.exec("cd /workspace && pytest --tb=short")

    # Parse test results
    passed = "passed" in output and "failed" not in output

    return {
        "is_correct": passed,
        "reasoning": output[-500:],  # Last 500 chars of output
        "metrics": {"exit_code": exit_code},
    }
```

## Troubleshooting

### "No execution environment"

Vivarium isn't running or isn't accessible:

```bash
vivarium status  # Check status
vivarium start   # Start if not running
```

### "No verify function"

The tasklist is missing `environment/verify.py`:

```bash
ls MyAgenticBenchmark/environment/
# Should show: seed.py verify.py
```

### Container Errors

Check Vivarium logs:

```bash
docker logs vivarium-server
```

---

## Related Pages

- [Installation](../getting-started/installation.md#agentic-evaluation-optional) — Setting up Vivarium
- [Run Evaluations](../howto/run-evaluations.md) — Running benchmarks
- [VivariumAgent API](../reference/api/agents.md) — Programmatic agent control
