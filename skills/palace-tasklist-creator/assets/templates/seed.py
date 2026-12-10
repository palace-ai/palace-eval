"""Seed: prepare container state before the agent runs."""


async def seed(seed_args, env):
    """Set up the container for this task.

    Args:
        seed_args: dict from the task's "seed_args" field in tasks.json
        env: Vivarium environment with async exec/read/write methods
    """
    # Write source files
    await env.write("/app/calculator.py", seed_args["bug_code"].encode())
    await env.write("/app/tests/test_calc.py", seed_args["test_code"].encode())

    # Install dependencies
    exit_code, output = await env.exec("pip install pytest", timeout=60)
    if exit_code != 0:
        raise RuntimeError(f"Setup failed: {output[-500:]}")
