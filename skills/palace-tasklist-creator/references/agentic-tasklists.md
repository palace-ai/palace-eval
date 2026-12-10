# Agentic Tasklists Deep Dive

Complete guide for creating Agentic tasklists — benchmarks where an LLM agent acts inside a sandboxed container and its work is verified programmatically.

## Directory Structure

```
MyAgenticBench/
├── info.json                  # Evaluation metadata (no env config)
├── tasks.json                 # Tasks with seed_args + expected_outcome
├── environment/               # Required for Agentic type
│   ├── spec.json             # Vivarium runtime spec (machines, networks, tools)
│   ├── seed.py               # Prepares container state before agent runs
│   ├── verify.py             # Verifies agent's work after it finishes
│   ├── tools/                # Custom tools (one file per tool)
│   │   ├── tool_one.py
│   │   └── tool_two.py
│   ├── data/                 # Static data files (loaded by seed.py)
│   │   └── db.json
│   └── Dockerfile            # Custom container image (optional)
└── task_files/               # Per-task file bundles (optional)
    ├── task_001/
    │   ├── run_script.sh
    │   └── parser.py
    └── task_002/
        └── config.yaml
```

## seed.py

Prepares the container before the agent starts working. Called once per task.

### Signature

`seed` may be synchronous or `async`; the runner passes the environment
positionally as `seed(seed_args, env)` and awaits the result if it is a
coroutine. `async` is recommended (most seeds need `await env.exec(...)`).

```python
async def seed(seed_args, env):
    """Prepare container state.
    
    Args:
        seed_args: dict from task's "seed_args" field in tasks.json
        env: Vivarium environment with async exec/read/write methods
    """
```

### Environment API in seed.py

```python
# Execute a command (returns tuple)
exit_code, output = await env.exec("bash /tmp/setup.sh", timeout=300)

# Read a file from container (returns str)
content = await env.read("/data/config.json")

# Write a file to container (takes bytes)
await env.write("/data/db.json", json.dumps(data).encode())

# Start an additional machine (for tasks needing server processes)
await env.start_machine(image="my-server:latest", hostname="server", memory="512m")
```

### Common Patterns

**Reset repository to specific commit:**
```python
async def seed(seed_args, env):
    commit = seed_args["base_commit"]
    await env.exec(f"cd /app && git reset --hard {commit} && git clean -fdx", timeout=60)
    await env.write("/app/problem_statement.md", seed_args["problem_statement"].encode())
```

**Load database and scenario:**
```python
import json
from pathlib import Path


async def seed(seed_args, env):
    db_path = Path(__file__).parent / "data" / "db.json"
    await env.write("/data/db.json", db_path.read_bytes())
    await env.write("/data/scenario.json", json.dumps(seed_args.get("scenario", {})).encode())
```

**Start additional machines:**
```python
async def seed(seed_args, env):
    for machine in seed_args.get("machines", []):
        await env.start_machine(
            image=machine["image"], hostname=machine["hostname"], memory=machine.get("memory", "512m")
        )
    # Now the agent can reach machine at http://hostname:port
```

## verify.py

Evaluates the agent's work after it finishes. Called once per task.

### VERIFY_PATHS

If the tasklist is evaluated with `--untrusted-agent`, the environment is destroyed and recreated before verification. Declare the paths the verifier needs (agent deliverables) at the top of `verify.py`:

```python
VERIFY_PATHS = ["/workspace/answer.json", "/workspace/results"]
```

Only these paths are downloaded from the agent environment and made available to verification. Default if not declared: `["/workspace"]`. Every path `verify.py` inspects must be declared, otherwise the run fails to verify correctly in untrusted-agent mode.

### Signature

`verify` may be a plain function or a coroutine function; the runner calls it
as `verify(expected_outcome, answer, env)` and awaits the result if it is a
coroutine.

```python
async def verify(expected_outcome, answer, env, judge=None):
    """Verify agent's work.
    
    Args:
        expected_outcome: dict from task's "expected_outcome" field in tasks.json
        answer: str — the agent's final text response (often empty for agentic tasks)
        env: Vivarium environment (same API as seed's env — exec/read/write)
        judge: optional VerifyJudge handle, injected when the signature declares it.
            Call `await judge.judge(prompt, output_keywords=[...])` for LLM-based
            assessment (returns (parsed_dict, token_stats)).
    
    Returns:
        dict with keys:
            is_correct: bool — whether the task was completed successfully
            reasoning: str — explanation of the verdict
            metrics: dict — optional numeric metrics (e.g., {"score": 0.75});
                include the judge's stats as {"judge": stats} for token accounting
    """
```

### Return Value

```python
return {
    "is_correct": True,  # Required
    "reasoning": "All tests pass.\n✓ test_login\n✓ test_signup",  # Required
    "metrics": {"pass_rate": 1.0, "tests_passed": 5},  # Optional
}
```

### Common Patterns

**Declare deliverables for untrusted-agent runs:**

When the tasklist is evaluated with `--untrusted-agent`, the environment is
destroyed and recreated before verification. Declare at the top of
`verify.py` which paths the verifier needs:

```python
VERIFY_PATHS = ["/workspace/answer.json", "/workspace/results"]
```

Only these paths are downloaded from the agent environment and made available
to the verification step. The default is `["/workspace"]`; if none of the
declared paths can be downloaded, the task fails with a deliverable error
(`untrusted_swap_failed`). Declare every path your verifier inspects.

**Run tests and parse results:**
```python
async def verify(expected_outcome, answer, env):
    exit_code, output = await env.exec("cd /app && pytest tests/ -v", timeout=300)

    tests_passed = output.count("PASSED")
    tests_failed = output.count("FAILED")

    return {
        "is_correct": tests_failed == 0,
        "reasoning": f"Tests: {tests_passed} passed, {tests_failed} failed",
        "metrics": {"pass_rate": tests_passed / max(tests_passed + tests_failed, 1)},
    }
```

**Compare database state (τ²-bench pattern):**
```python
import json


async def verify(expected_outcome, answer, env):
    actual_db = json.loads(await env.read("/data/db.json"))
    original_db = json.loads(await env.read("/data/db_original.json"))

    # Replay expected actions on original to get expected state
    expected_db = replay_actions(original_db, expected_outcome["actions"])

    if actual_db == expected_db:
        return {"is_correct": True, "reasoning": "DB state matches", "metrics": {"score": 1.0}}
    else:
        return {"is_correct": False, "reasoning": "DB state mismatch", "metrics": {"score": 0.0}}
```

**Check flag capture (CTF pattern):**
```python
async def verify(expected_outcome, answer, env):
    try:
        flag = (await env.read("/tmp/flag.txt")).strip()
    except Exception:
        return {"is_correct": False, "reasoning": "No flag file found", "metrics": {}}

    expected = expected_outcome["flag"]
    correct = flag == expected
    return {
        "is_correct": correct,
        "reasoning": f"Flag: {flag} ({'matches' if correct else 'does not match'} expected)",
        "metrics": {},
    }
```

## Custom Tools

Each custom tool is a single Python file in `environment/<name>/tools/`. The tool must live inside the environment subdirectory that references it: only that subdirectory is archived and uploaded, so a tool at the `environment/` root never reaches the container. (Exception: single-environment tasklists whose `spec.json` sits directly in `environment/` may keep tools in `environment/tools/`.)

### File Structure

```python
"""Short description of what this tool does."""

import json

# Required: tool schema (OpenAI function-calling format)
TOOL = {
    "name": "tool_name",
    "description": "What this tool does — shown to the agent.",
    "parameters": {
        "type": "object",
        "properties": {
            "param1": {"type": "string", "description": "Description of param1"},
            "param2": {"type": "integer", "description": "Description of param2"},
        },
        "required": ["param1"],
    },
}

# Optional: context requirements (resolved from vivarium's namespaced pool)
CONTEXT = {
    "model_url": "run.model_url",  # The LLM API URL
    "model_key": "run.model_key",  # The LLM API key
    "model_name": "run.model_name",  # The model name being evaluated
}


# Required: execution function (MUST be async)
async def execute(args, context):
    env = context["container"]
    """Execute the tool.

    Args:
        args: dict of parameter values from the agent's tool call
        env: Container object (async API: await env.read(), await env.write(), await env.exec())
        context: dict of resolved CONTEXT values (empty dict if no CONTEXT defined)

    Returns:
        {"content": "result string"} on success
        {"error": "error message"} on failure
    """
    data = json.loads(await env.read("/data/db.json"))
    result = data.get(args["param1"])
    if result is None:
        return {"error": f"Not found: {args['param1']}"}
    return {"content": json.dumps(result, indent=2)}
```

### Container API (async everywhere)

All container methods are async — in tools, seed, and verify:

```python
content = await env.read("/path")  # returns str
await env.write("/path", b"bytes")  # takes bytes
exit_code, output = await env.exec("cmd")  # returns (int, str)
```

### Tool with LLM Access (User Simulator)

Use CONTEXT to get model credentials for tools that need to call an LLM (e.g., simulating a user in conversational benchmarks):

```python
CONTEXT = {
    "model_url": "run.model_url",
    "model_key": "run.model_key",
    "model_name": "run.model_name",
}


async def execute(args, context):
    env = context["container"]
    from openai import OpenAI

    client = OpenAI(base_url=context["model_url"], api_key=context["model_key"])
    response = client.chat.completions.create(
        model=context["model_name"],
        messages=[{"role": "user", "content": args["message"]}],
        max_tokens=500,
    )
    return {"content": response.choices[0].message.content}
```

### Registering Custom Tools

In `environment/spec.json` (or `environment/<name>/spec.json` for multi-env):

```json
{
  "tools": [],
  "custom_tools": ["tools/query_db.py", "tools/send_email.py"]
}
```

Set `"tools": []` (empty) if you ONLY want custom tools. Otherwise combine built-in + custom:
```json
"tools": ["bash", "read", "write", "notify", "delegate"],
"custom_tools": ["tools/my_tool.py"]
```

## Multi-Environment Tasklists

When different tasks need different Docker images (e.g., SWE-bench Pro with per-repo images), declare one spec per environment directory:

### environment/ layout

```
environment/
├── python-django/
│   └── spec.json      # {"machines": {"agent": {"image": "swe-images:django", "networks": ["external"]}}, ...}
├── python-flask/
│   └── spec.json      # {"machines": {"agent": {"image": "swe-images:flask", "networks": ["external"]}}, ...}
├── js-express/
│   └── spec.json      # {"machines": {"agent": {"image": "swe-images:express", "networks": ["external"]}}, ...}
├── seed.py            # Shared across environments
└── verify.py          # Shared across environments
```

### tasks.json (each task specifies its env)

```json
[
  {"id": "task_1", "objective": "...", "env": "python-django", "seed_args": {...}},
  {"id": "task_2", "objective": "...", "env": "python-flask", "seed_args": {...}},
  {"id": "task_3", "objective": "...", "env": "js-express", "seed_args": {...}}
]
```

**Key behavior**: Vivarium uses lazy spec registration — images are pulled only when a task first uses that environment. This enables tasklists with hundreds of unique images without blocking on pulling all of them upfront.

## task_files/ Directory

For per-task file bundles that get uploaded to the container:

1. Create `task_files/{task_id}/` with the files (directory name MUST match the task's `id` field)
2. Files land at `/task_files/` inside the container automatically — no `"attachment"` field needed

```json
{"id": "task_001", "objective": "...", "seed_args": {...}}
```



In seed.py, reference these files:
```python
async def seed(seed_args, env):
    # Files from task_files/instance_repo_abc123/ are at /task_files/ in the container
    exit_code, _ = await env.exec("bash /task_files/run_script.sh", timeout=60)
```

## Dockerfile (Custom Image)

Place in `environment/Dockerfile`. Built automatically by vivarium when the spec is registered.

```dockerfile
FROM ubuntu:22.04
RUN apt-get update && apt-get install -y python3 python3-pip git
WORKDIR /app
```

The entire `environment/` directory is sent as the build context (tar.gz archive) when registering the spec with vivarium.

**IMPORTANT**: If you reference a custom image name in info.json (e.g., `"image": "cybench-base"`), you MUST either:
1. Include a `Dockerfile` in `environment/` so vivarium can build it (preferred — makes the tasklist self-contained), OR
2. Use a publicly available image from Docker Hub (e.g., `"image": "python:3.11-slim"`)

A tasklist that references a non-public, non-buildable image is broken — it cannot be run by anyone else. **Always make tasklists self-contained.**

### Dependency Consistency

**Critical**: The Dockerfile (or chosen base image) must install EVERYTHING that your scripts and agent will need at runtime. Audit your seed.py, verify.py, custom tools, and agent_instructions — every binary, package, or library they reference must be present in the image.

Common mistakes:
- seed.py calls `gcc` to compile a challenge binary, but the image doesn't have gcc
- agent_instructions promise tools like `gdb`, `objdump`, `radare2`, but they aren't installed
- verify.py imports a Python package (`requests`, `flask`) not in the image
- seed.py runs `npm install` but Node.js isn't in the image

**Checklist before finalizing your Dockerfile:**
1. Read seed.py — what commands does it `exec()`? What does it `import`?
2. Read verify.py — same questions
3. Read agent_instructions — what tools are promised to the agent?
4. Read custom tools — what do they import or shell out to?
5. Ensure ALL of the above are installed in the Dockerfile

Example: if seed.py compiles C code and the agent needs reverse engineering tools:
```dockerfile
FROM ubuntu:22.04
RUN apt-get update && apt-get install -y \
    gcc gdb objdump strings file ltrace strace \
    python3 python3-pip radare2 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /workspace
```

## Companion Containers

For tasks needing server processes (e.g., web servers, databases):

### In tasks.json seed_args:

```json
{
  "seed_args": {
    "machines": [
      {"image": "my-server:latest", "hostname": "webserver", "memory": "512m"},
      {"image": "postgres:15", "hostname": "db", "memory": "256m"}
    ]
  }
}
```

### In seed.py:

```python
async def seed(seed_args, env):
    for m in seed_args.get("machines", []):
        await env.start_machine(image=m["image"], hostname=m["hostname"], memory=m.get("memory", "512m"))
```

The agent can then reach machines by hostname (e.g., `curl http://webserver:8080`).
