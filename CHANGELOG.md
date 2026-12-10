# Changelog

All notable changes to PALACE will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.5.0] - 2026-12-10

### Added

- **LLM judge in agentic `verify()`**: a tasklist's `verify.py` can declare a
  `judge` keyword (or `**kwargs`) in its signature and receive a `VerifyJudge`
  handle — `verify(expected_outcome, answer, ctx, judge=...)`. The signature
  is the single contract: naming the parameter is the opt-in; there is no
  `info.json` declaration. PALACE builds the judge from the same
  configuration QA and Criteria Evaluation use (`judge_model`/`judge_url`
  config, `JUDGE_MODEL`/`JUDGE_API_URL` env vars). `Judge.judge()` gains a
  per-call `output_keywords` override so one judge instance can serve callers
  with different response schemas, and skips empty system messages. The judge
  is constructed outside the infra-error classification boundary, so a
  misconfigured judge raises `JudgeConfigurationError` (fatal) instead of
  grading the model incorrect. Judge usage is preflight-checked before
  dispatch, detected from the loaded verify signatures, so judge-declaring
  tasklists fail fast when the judge model is not configured. Token/timing
  stats flow through the existing `metrics["judge"]` channel into the run's
  judge aggregation.
### Fixed

- **Documentation audit corrections** (cross-unit structure pass):
  - `docs/reference/metrics.md` and `docs/concepts/evaluation-pipeline.md`
    described `evaluated_count` as "tasks that received a real answer" — the
    pre-1.4.3 gate. Since the verification-gate change, `evaluated_count`
    counts all completed agent runs, including runs without a final answer
    (verified with an empty answer); only error/unsupported outcomes are
    excluded. Both passages now match `evaluation/orchestrator.py`.
  - `skills/palace-tasklist-creator` (reference guide, SKILL.md gotchas,
    templates, `validate_tasklist.py`) claimed `seed.py`/`verify.py` MUST be
    async and used inconsistent parameter names (`container`/`ctx` vs the
    main docs' `env`). The runner accepts plain functions and awaits the
    result only if it is a coroutine; the skill now matches
    `docs/task-types/agentic.md` and the validator accepts both forms.
  - All `pip install vivarium-ai` instructions now note that the package is
    pending publication to PyPI (installing it today fails with "No matching
    distribution found").
  - `docs/howto/run-evaluations.md` "All Options" table listed 10 of the 17
    `palace run` options; the table now mirrors the CLI reference
    (`--concurrency`, `--endpoint-type`, `-p/--param`, `--harness`,
    `--vivarium-url`, `--keep-last-env`, `--untrusted-agent` added) and links
    to `docs/reference/cli.md` as the authoritative list.
- **Agentic agent-timeout metrics**: the graceful-timeout error result
  (`VivariumAgent.run()`) now carries the last observed run metrics
  (steps/tool_calls/input_tokens/output_tokens/compute_seconds), matching
  the documented "token/step metrics preserved" contract in
  `docs/task-types/agentic.md` — previously the return was bare, so a
  3-hour timeout discarded all per-run accounting. When the deadline has
  already elapsed before any poll succeeds (in practice only reachable
  before the first poll; sustained poll failures instead abort with
  `reason="vivarium_unreachable"`), the result still has no metrics.
- `docs/howto/debug-evaluations.md` showed `objective`/`expected` in the
  example `detailed_report` entry without noting they require
  `report_detail="full"`; the default-detail field set is now stated
  alongside the example, matching `docs/reference/metrics.md`.

### Changed

- **Restored `--offset` on the unified CLI**: `palace run` now accepts
  `--offset N` to skip tasks from the beginning (compose with `-l/--limit`,
  e.g. `--offset 80 -l 5` for tasks 80-84). The flag previously existed only
  on the legacy `palace-run` entrypoint (the flag was dropped there in 1.4.0
  in `396931a`; the entrypoint itself was deleted in 1.4.1); the
  `task_offset` `Evaluation` parameter is unchanged and the CLI flag wires
  directly to it.

- **Removed the per-machine `idle` key from `environment/spec.json`**: the
  field was never read — machine lifecycle in the vivarium runtime is
  role-based, not idleness-based — and it is not part of the documented
  schema or the bundled `agentic-spec.json` template. The init wizard no
  longer emits it, so newly generated tasklists match the template and docs.

## [1.4.3] - 2026-11-12

### Changed

- **Verification gates on run outcome, not on the answer**: a completed agent
  run (`outcome == "success"`) is now always verified — the answer is
  verification *input*, not verification *eligibility*. Previously the gate
  was `answer is not None`, so an agent that finished its work without
  emitting final text was never verified, yet the fabricated result inherited
  `outcome="success"` with `is_correct=false` — the task counted in the
  accuracy denominator and was auto-failed without being graded. Observed on
  Tau2-bench-Airline (job 1432): 49/50 tasks ran the full agent loop
  (25–47 steps, DB mutations, ~200K input tokens each) and were then silently
  discarded as accuracy 0.00.
  - **Agentic** tasklists (env-based verification) benefit most: the task is
    graded on the environment state (DB, files, conversation log) and may
    still pass. The Tau2 verifier needs the final text only for
    `communicate_info`, which is file-backed anyway.
  - **Answer-based** task types handle empty answers natively: Criteria
    Evaluation, QA, and Instruction Following short-circuit to incorrect
    without spending a judge call (Instruction Following additionally guards
    against vacuously-true constraints — 16 of 25 checkers return true on an
    empty string); Classification fails on the missing tags through its
    normal path.
  - Answerless completed runs carry `operational.final_answer: false` in the
    report entry as a diagnostic marker.
- **Untrusted-agent swap gate aligned with the verification gate**:
  `--untrusted-agent` now swaps to a fresh environment for *every* completed
  run, not only answered ones. Since answerless runs are now verified, the
  swap must run too — otherwise an answerless agent could grade itself
  against its own (potentially tampered) environment.

### Fixed

- **Swap-failure results preserve run evidence**: an `UntrustedSwapError`
  result now carries the answer, harness stderr, and elapsed time alongside
  the existing metrics preservation, instead of dropping all diagnostics at
  the moment they are most needed for post-mortem.

## [1.4.2] - 2026-11-09

### Fixed

- **Vivarium lifecycle stages now retry transient infrastructure failures**:
  the task-files upload, seed execution, untrusted-swap steps
  (fresh-env creation, re-seeding, deliverable re-upload) and the teardown
  `destroy()` had no retry protection — a single transient `ReadTimeout` or
  5xx escaped as a raw `task_error` and errored the whole task (observed as
  the `task_error: ReadTimeout` errors in SWE-bench-Pro jobs). These stages
  now share a common `retry_transient` helper in `palace.utils.infra_errors`
  (4 retries, 5 s interval, reusing the existing `is_infra_error`
  classification). Seed re-runs are safe (they reset the repo to its baseline
  first); destroys are idempotent server-side. Error semantics are
  unchanged when the budget is exhausted.
- **Run-poll 404 treated as transient**: the vivarium orchestrator collapses
  any worker-side hiccup (connect error, timeout, non-200) into a 404 when
  only one worker is registered, so polling an existing run could abort the
  task with `agent_error: 404` for a run that completed server-side. The
  poll loop now counts a 404 like any other transient error (bounded by the
  existing consecutive-failure budget).
- **Verify-file injection retry**: `_inject_verify_files` sat outside
  `verify()`'s try block, so a transient error there escaped unclassified as
  `task_error` instead of `verify_infra_error`. It now applies the same
  retry budget before that classification is reached.
- **Per-task progress lines showed `elapsed=0.0s`**: renderers read
  `report_entry["elapsed_time"]`, a field removed when the `operational`
  bucket was introduced (1.4.2). They now read
  `operational.timing.wall_seconds`. The dispatch error-path entry also
  emits `operational` (same shape as normal entries) instead of the stale
  `elapsed_time` key — restoring the documented identical-key-set guarantee.

### Added

**Operational metrics bucket.** Per-task observability metrics now live in a
single `operational` object, nested by metric type — `timing` (durations),
`throughput` (rates), `tokens` (server counts), `chunks` (client-observed
delivery facts) — with `reasoning_status` at the bucket root as the regime
flag. Key sets are identical on every endpoint (`null` when an endpoint does
not provide a metric or the reasoning regime makes it unreliable — the JSON
shape is stable across OpenAI-compatible, Azure, Anthropic and vivarium
endpoints). Vocabulary: *prefill = input*, *generation = output = reasoning +
content*, *total = prefill + generation*.

- **`operational.timing`** — `total_seconds` (client request duration, t0 to
  full stream consumption), `wall_seconds` (whole agent run including
  retries), `ttfc_seconds` (first output chunk — nulled when
  reasoning is hidden or unknown, as it absorbs invisible reasoning time),
  `ttfcc_seconds` (first *content* chunk — exact in streamed mode, exact in
  hidden mode where the first chunk is content, `= ttfc` with no reasoning,
  nulled in unknown mode), and a `server` sub-object with the verbatim
  latency checkpoint (Azure APIM): `engine_ttft_seconds`,
  `service_ttft_seconds`, `user_visible_ttft_seconds`,
  `pre_inference_seconds`, `engine_tbt_seconds`, `service_tbt_seconds`,
  `engine_ttlt_seconds` (normalized ms → seconds).
- **`operational.throughput`** — client-derived `prefill_cps`
  (input / ttfc), `generation_cps` (output / generation window),
  `content_cps` (content / content window; the exact hidden-mode fallback),
  `total_cps` ((input+output) / full span — the only client rate available
  in unknown mode, and robust to buffered delivery). Phase rates carry the
  buffered-delivery (`output_chunks ≤ 2`) and 1-second minimum-window
  guards; `total_cps` is exempt from both.
- **`operational.tokens`** — `input_tokens`, `output_tokens` (all generated,
  including hidden reasoning), `reasoning_tokens` (server-reported subset,
  `null` when not reported).
- **`operational.chunks`** — `output_chunks`, `reasoning_chunks`.
- **Regime-conditioned nulls**: with hidden reasoning, `ttfc_seconds`,
  `prefill_cps` and `generation_cps` are nulled (the client window absorbs
  invisible reasoning time); with unknown reasoning status, the entire
  client-side timing/throughput block is nulled (better null than wrong) —
  `total_cps` included, since the token accounting cannot be certified.
  Server fields are regime-independent.
- **Run-level aggregates** mirror the nesting: `metrics.operational.timing`,
  `.throughput` and `.timing.server` carry `_mean` / `_min` / `_p50` / `_p95`
  / `_max` of each field across tasks that reported a value (over per-task
  values, insensitive to task-duration differences; nearest-rank percentiles,
  `_p95` surfaces tail latency the mean hides). Console summary shows client
  TTFC (p95), total tokens and, when available, server TTFT/TBT.

### Changed

- **Run-level aggregates add p50/p95**: `ttfc_seconds`, `ttfcc_seconds`,
  `throughput.*` and `timing.server.*` aggregates now carry
  `_mean` / `_min` / `_p50` / `_p95` / `_max` (nearest-rank percentiles;
  `_p95` surfaces tail latency that the mean hides). Summary line for
  time-to-first-chunk shows p95 instead of max.
- **Retry visibility**: per-task `operational.attempts` counts the API calls
  behind the successful request (1 = no retry; from the OpenAI-compatible
  transport layer). Run-level `operational.attempts` aggregates `total` and
  `max`. Vivarium agents report `null`.
- **`operational.chunks.total_chunks`**: all stream frames, including
  role/usage-only ones — makes gateway buffering directly visible (large gap
  vs `output_chunks`, the condition the buffered-delivery guard detects).

### Improved

- **Anthropic `reasoning_tokens` no longer always null**: read from
  `usage.output_tokens_details.thinking_tokens` in the final message
  (SDK ≥ 0.69). `reasoning_status` now correctly resolves to `hidden`/`none`
  instead of `unknown` for thinking-enabled Claude runs; hidden-mode
  suppression rules apply as documented.
- **Docs**: reference examples (`metrics.md`, quickstart, examples,
  evaluation-pipeline concepts page) updated to the `operational` schema —
  removed stale `total_time` / `elapsed_time` fields.

## [1.4.1] - 2026-11-03

### Removed
- **Deprecated CLI entrypoints deleted**: `palace-cli`, `palace-run` and
  `palace-download` (and the `palace/entrypoints/` package) are removed
  outright. The v1.4.0 banner shims broke the CI "Verify CLI entrypoints"
  check (exit 1 on `--help`); the entrypoints now no longer install at all —
  use `palace`, `palace run`, `palace download`. CI verifies only the unified
  entrypoints. Docs and skill references updated accordingly.

## [1.4.0] - 2026-11-03

### Changed
- **Download module consolidation**: the download engine moved from
  `palace/entrypoints/download/palace_download.py` to `palace/download/engine.py`,
  and `conversion_recipes.json` is now the single source of truth for public
  benchmark conversion recipes (`public_datasets_info.json` deleted; its schema
  moved alongside as `conversion_recipes.schema`). `palace.download` is now a
  real package (API + engine + data) rather than a façade over the legacy
  entrypoints module. Internal importers (palace-gradin) updated to
  `palace.download.engine`. The deprecated `palace-cli`, `palace-run` and
  `palace-download` commands are removed outright (entrypoints, shim modules
  and the `palace/entrypoints/` package deleted) — use `palace`, `palace run`
  and `palace download`.
- **Agentic per-task time budget raised 2h10m → 3h30m**: the dispatch-level
  `task_timeout` (12600s) now sits *above* the agent's graceful 3 h timeout
  (10800s) instead of below it. Previously the hard `asyncio.wait_for` fired
  first (7800s), so tasks exceeding ~2h10m were killed with a bare
  `TimeoutError` — no `AgentResult`, no token/step metrics, vivarium run left
  unreconciled (job-1361: task 6/100 timed out at 2h09m mid-verification with
  171 tool calls discarded). The agent timeout now wins the race: vivarium
  cancels the run server-side, metrics are preserved, and dispatch headroom
  covers seeding, the untrusted-agent swap, and verification.

## [1.3.1] - 2026-10-23

### Fixed
- **Task failure isolation** (`--untrusted-agent` swap failures no longer abort the job):
  a failed untrusted-agent swap (e.g. HTTP 500 while downloading `VERIFY_PATHS`)
  now becomes a per-task error outcome (`untrusted_swap_failed: ...`, excluded
  from the accuracy denominator) and the evaluation continues with the remaining
  tasks. Previously one worker-side 500 raised `FatalEvaluationError` and aborted
  the entire job — 522-task run lost after 88 completed tasks. Swap downloads
  retry transient failures with exponential backoff (2s→60s, 5 attempts); a 404
  gets one immediate retry (destroy/race transient), then fails the task
  permanently (the agent deleted its own deliverable). `UntrustedSwapError` is
  deliberately **not** a `FatalEvaluationError`.
- **Judge misconfiguration fails in seconds, not after an agent run**: judge
  configuration (model + URL) is validated in a preflight before task dispatch
  for QA and Criteria Evaluation tasklists, via the new shared
  `palace.judge.validate_judge_config` (also used by `Judge.__init__`).
  Previously the lazy per-task `Judge` construction raised only after the first
  task's agent had already completed — burning a full agent run to discover a
  missing `judge_model`.

## [1.3.0] - 2026-10-21

### Fixed
- **Verify-stage infrastructure errors no longer counted as incorrect**: exceptions
  during agentic verification that indicate harness failure (HTTP 504/5xx gateway
  timeouts, connection errors, read timeouts, task-budget timeouts, disk-pressure
  422) are now recorded as `outcome: "error"` and excluded from the accuracy
  denominator, instead of being graded as wrong answers. Previously a single
  orchestrator 504 during the verify exec misclassified the task as failed —
  65 of 98 failures in one SWE-bench-Pro run. Genuine verify bugs still grade
  as `incorrect`. Classification lives in the new shared
  `palace.utils.infra_errors.is_infra_error`, also reused by the vivarium agent
  for retry decisions.
- **`--untrusted-agent` verification hardening**:
  - Verification now runs in a **freshly provisioned environment** re-seeded from
    trusted local tasklist sources (seed function + task_files), never from agent-
    environment state — a compromised agent can no longer tamper with the verifier
    (e.g. rewrite `parser.py` to always report PASSED). Agent deliverables (paths
    declared in `VERIFY_PATHS`) are downloaded from the agent environment and
    overlaid on the seeded baseline; seeding runs *before* the overlay so the
    seed reset cannot wipe uploaded work.
  - **Fail fast when no deliverable survives**: if none of the `VERIFY_PATHS` can
    be downloaded from the agent environment, the task fails with a diagnostic
    listing (paths attempted + error details, never blank — exception type is
    included when the message is empty) instead of silently verifying a pristine
    environment, which would grade the harness rather than the agent.
    *(Since 1.3.1 this is a per-task error, not a job-aborting fatal error.)*
  - Task files upload failure to the fresh environment is a hard error, not a
    skipped step.

### Changed
- Default agentic agent timeout raised from 2 h (`7200 s`) to 3 h (`10800 s`).

### Added
- Test suite for infrastructure-error classification
  (`tests/test_infra_error_classification.py`).

## [1.2.0] - 2026-10-01

### Added
- **Token usage tracking**: Comprehensive token and timing metrics for all API calls
  - `input_tokens`, `output_tokens`, `compute_seconds` tracked per task
  - Aggregated metrics at run level: total tokens, compute time, throughput (tok/s)
  - Judge token usage tracked separately for LLM-as-judge evaluations
  - Throughput calculated as `output_tokens / compute_seconds` (excludes retry wait times)
- **Task offset**: New `--offset` CLI argument and `task_offset` parameter on
  `Evaluation.__init__` to skip tasks (e.g., `--offset 80 --limit 5` for tasks 80-84;
  the CLI flag was later removed in 1.4.0, leaving `task_offset` Python-API-only)
- Evaluation summary now displays token counts, timing, and throughput

### Changed
- Renamed `task_amount_limit` to `task_limit` for consistency
- `model.generate()` now returns `(text, stats)` tuple instead of just `text`
- `Judge.judge()` now returns `(parsed_result, stats)` tuple
- Vivarium agent metrics normalized: `tokens_in`/`tokens_out` → `input_tokens`/`output_tokens`

### Improved
- `AzureOpenAIModel` now inherits from `OpenAIModel` (reduced code duplication)
- Extracted display formatting to `_print_evaluation_summary()` method

## [1.1.5] - 2026-09-29

### Changed
- Updated official HuggingFace tag for tasklist discovery from `palace-tasklist` to `palace`

## [1.1.4] - 2026-09-25

### Added
- Fallback to root-level `seed.py` for multi-environment agentic tasklists
- OMP vivarium harness option
- `--keep-last-env` flag to preserve last vivarium environment for debugging

### Improved
- Enhanced trace logging for vivarium execution

## [1.1.3] - 2026-09-17

### Added
- **Harness selection**: Choose agent harness for Vivarium execution via `--harness` / `-h` CLI flag
  - `builtin`: Standard ReAct agent loop (default at the time; the default later changed to `omp`)
  - `pi`: Pi-style agent (https://pi.dev/)
- `harness` parameter added to `Evaluation` class, `evaluate()` function, and `VivariumAgent`
- Interactive wizard now prompts for harness selection when agentic mode is enabled
- Vivarium SDK `run()` method now accepts `sandbox_harness` parameter

## [1.1.0] - 2026-09-09

### Added
- **Runtime spec separation**: Vivarium runtime configuration now lives in `environment/spec.json` instead of `info.json["env"]`
- Support for multi-environment tasklists via `environment/*/spec.json` pattern
- `palace init --agentic` now generates `spec.json`, `seed.py`, and `verify.py` templates
- `palace info` displays spec.json contents for agentic tasklists

### Changed
- `info.json["env"]` is deprecated (still works with warning) — migrate to `environment/spec.json`
- spec.json is opaque to palace-eval; vivarium owns the format entirely

### Improved
- Better error messages for malformed spec.json files
- Validator now checks for spec.json existence instead of validating env structure

## [1.0.15] - 2026-09-02

### Fixed
- Connection refused errors (`Errno 111`) now fail immediately instead of retrying for 24 hours
- Other transient connection errors (timeouts, resets, rate limits) still retry as before

## [1.0.14] - 2026-09-02

### Changed
- Migrated to Anthropic SDK v1.x (`anthropic>=1.0.0`)
- Extra params (`temperature`, `thinking`, etc.) now passed via `extra_body` instead of kwargs

## [1.0.13] - 2026-09-01

### Fixed
- Fixed async generator cleanup error on exit ("generator didn't stop after athrow()") by properly closing API clients
- `APIAgent` now closes its underlying HTTP client in `on_tasklist_end()`

## [1.0.12] - 2026-09-01

### Fixed
- Fixed circular import error when importing `palace.entrypoints.download.palace_download`
- Moved `resolve_local_path()` from `palace.download` to `palace.utils.paths` (re-exported for backward compatibility)

## [1.0.11] - 2026-09-01

### Improved
- Empty API response errors now include diagnostic details: `finish_reason`, `chunks`, `reasoning_chars`, and `usage` (when available)
- Helps diagnose reasoning model failures (e.g., token budget exhaustion during thinking phase)

### Changed
- Refactored `APIModel` streaming logic: extracted `_collect_openai_stream()` and `_extract_text_from_content()` to base class for DRY

## [1.0.10] - 2026-08-31

### Added
- `objective_template` field in `info.json` for wrapping task objectives with a template
- Dict objectives: `"objective": {"key": "value"}` for multi-placeholder templates
- Strict validation of template/objective compatibility at both `palace validate` and load time

## [1.0.9] - 2026-08-27

### Added
- `VivariumAgent` now passes `extra_params` to vivarium — enables `reasoning_effort` and other model-specific parameters for agentic evaluations

## [1.0.8] - 2026-08-27

### Added
- Auto-detection of Azure endpoints from URL pattern (`azure-api.net`, `openai.azure.com`) — judge and model calls now use correct Azure API format without requiring explicit `endpoint_type`

## [1.0.7] - 2026-08-27

### Removed
- Pre-flight `/models` endpoint check — was incompatible with Azure and other non-OpenAI providers. Connectivity errors now surface naturally on first API call with provider-specific messages.

## [1.0.6] - 2026-08-27

### Added
- `JudgeConfig` dataclass for configuring judge endpoint, key, model, and extra parameters
- Judge extra parameters support: pass `extra_params` (e.g., `reasoning_effort`, `temperature`) to the judge model
- `JudgeConfig` exported from `palace` package: `from palace import JudgeConfig`

### Changed
- `Evaluation` class now accepts `judge_config: JudgeConfig` parameter instead of separate `judge_url`, `judge_key`, `judge_model` parameters
- Cleaner internal API: judge configuration threaded as single object through dispatch pipeline

## [1.0.5] - 2026-08-27

### Added
- Interactive wizard mode: `palace run` with no arguments launches a guided setup for model selection, tasklist selection, and evaluation options

## [1.0.4] - 2026-08-26

### Fixed
- Wrong model name now caught upfront for all run modes (not just non-agentic), before any tasks run
- Vivarium connectivity checked immediately on startup — wrong URL fails fast with a clear error instead of hanging

## [1.0.3] - 2026-08-26

### Fixed
- `palace run --agentic` now correctly reads `vivarium_url` from config file / `VIVARIUM_URL` env var instead of always auto-starting a local vivarium
- `palace config set` now warns when an env var or `.env` file is shadowing the key being set, and identifies the source file

### Added
- `--vivarium-url` option on `palace run` to override the vivarium service URL per-run



### Fixed
- `palace run --agentic` now correctly reads `vivarium_url` from config file / `VIVARIUM_URL` env var instead of always auto-starting a local vivarium
- `palace config set` now warns when an env var (or `.env` file) is shadowing the key being set

### Added
- `--vivarium-url` option on `palace run` to override the vivarium service URL per-run

## [1.0.2] - 2026-08-24

### Fixed
- API key now optional for endpoints that don't require authentication
- Judge URL can now be configured separately from model URL
- Improved error messages for malformed URLs or unavailable model names
- Tasklist name resolution for `org--name` folder format

### Changed
- Improved `config unset` command messages
- Now showing results path after evaluation completes

### Added
- `--param` / `-p` option for `palace run` to pass extra model parameters

## [1.0.1] - 2026-08-05

### Added
- Unified `palace` CLI replacing fragmented entrypoints (`palace-cli`, `palace-run`, `palace-download`)
- `palace config set/get/unset` for persistent configuration in `~/.config/palace/config.yaml`
- `palace config env` to show environment variable mappings for CI/Docker
- Tag-based benchmark discovery from HuggingFace and GitHub
- Custom source management via `palace sources add/rm`
- Tasklist authoring tools: `palace init`, `palace validate`, `palace publish`

### Changed
- Configuration priority: CLI flags > environment variables > config file
- Old entrypoints (`palace-cli`, `palace-run`, `palace-download`) now show deprecation banner

### Fixed
- Pin `mcp<2` to avoid breaking API change
- Updated URLs to code.europa.eu

## [1.0.0] - 2025-08-03

### Added
- Initial open-source release under EUPL-1.2 license
- 27+ vetted benchmark tasklists covering reasoning, knowledge, safety, multilingual, multimodal, and agentic capabilities
- Five task types: QA, Classification, CriteriaEvaluation, InstructionFollowing, Agentic
- HuggingFace-based tasklist distribution via `palace-download`
- Three usage modes: interactive CLI (`palace-cli`), direct command (`palace-run`), programmatic API (`from palace import evaluate`)
- Agentic evaluation support via Vivarium runtime integration
- Concurrent task evaluation with configurable parallelism
- LLM-based judge for answer verification
- I/O adapters for specialized model formats
- Support for multimodal inputs (images, audio, documents)
- 4-state evaluation outcomes (correct, incorrect, error, unsupported)
- Long-context benchmark support (BABILong, LongBench v2, RULER)

### Benchmarks included
- **Knowledge & Reasoning**: SimpleQA, SimpleQA-Verified, HotpotQA, Humanity's Last Exam, SuperGPQA, GPQA Diamond, MUSR
- **Academic & Math**: MMLU, MMLU-Pro, MATH-500, AIME 2025, BBH, HellaSwag
- **Multilingual**: MMMLU, MGSM, Belebele
- **Long Context**: BABILong (4k-128k), LongBench v2
- **Multimodal**: MMMU, MMMU Pro, VLSBench
- **Instruction Following**: IFEval
- **Agentic**: GAIA, AssistantBench
- **Domain-Specific**: CURIE-protein

[1.0.2]: https://code.europa.eu/palace/palace-eval/-/releases/v1.0.2
[1.0.1]: https://code.europa.eu/palace/palace-eval/-/releases/v1.0.1
[1.0.0]: https://code.europa.eu/palace/palace-eval/-/releases/v1.0.0
