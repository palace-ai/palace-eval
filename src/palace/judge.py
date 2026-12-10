# Copyright (C) 2025 European Union
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the European Union Public Licence (EUPL) v. 1.2
# as published by the European Union.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# European Union Public Licence for more details.
#
# You should have received a copy of the European Union Public Licence
# along with this program. If not, see <https://joinup.ec.europa.eu/collection/eupl/eupl-text-eupl-12>.

"""LLM-based judge for evaluating task outputs.

The Judge class extracts structured data from LLM responses using XML tags.
It supports both flat and nested tag structures with automatic retry on parse failures.

Usage Examples
--------------

Flat tags (simple):
    judge = Judge(
        judge_model="gpt-4o",
        judge_prompt="Evaluate and respond with <reasoning>...</reasoning><judgement>...</judgement>",
        output_keywords=["reasoning", "judgement"]
    )
    result = judge.judge("Is the sky blue?")
    # Returns: {"reasoning": "The sky appears blue due to...", "judgement": "Correct"}

Nested tags (for complex structured output):
    judge = Judge(
        judge_model="gpt-4o",
        judge_prompt="...",
        output_keywords={
            "clarity": ["discussion", "best", "gap"],
            "accuracy": ["discussion", "best", "gap"]
        }
    )
    result = judge.judge(prompt)
    # Returns: {
    #     "clarity": {"discussion": "...", "best": "A", "gap": "3"},
    #     "accuracy": {"discussion": "...", "best": "B", "gap": "2"}
    # }

Leaf tags (nested structure with some tags having no children):
    output_keywords = {
        "summary": [],  # Empty list = leaf tag, extracts content directly
        "details": ["pros", "cons"]  # List = extract these children
    }
    # Returns: {"summary": "text content", "details": {"pros": "...", "cons": "..."}}

Deep nesting (arbitrary depth):
    output_keywords = {
        "evaluation": {
            "technical": ["accuracy", "completeness"],
            "style": ["clarity", "tone"]
        }
    }
    # Returns nested dict mirroring the structure
"""

import re
from typing import Any

from palace.evaluation.judge_config import JudgeConfig
from palace.models.api_model import create_api_model
from palace.utils.constants import get_judge_key, get_judge_url
from palace.utils.exceptions import JudgeConfigurationError
from palace.utils.printing import print


def validate_judge_config(
    judge_model: str | None,
    resolved_url: str | None,
) -> None:
    """Validate judge configuration, raising JudgeConfigurationError if invalid.

    Single source of truth for judge config validation. Called by
    Judge.__init__ (lazy, per-task) and by the evaluation preflight
    (before dispatch, so misconfiguration costs seconds, not a completed
    agent run).

    Args:
        judge_model: Resolved judge model name (config/param/env).
        resolved_url: Resolved judge API URL (config/param/env).

    Raises:
        JudgeConfigurationError: If model or URL is missing.
    """
    if not judge_model:
        raise JudgeConfigurationError(
            "judge_model is required but not set. Set via:\n"
            "  - palace config set judge_model <model>\n"
            "  - JUDGE_MODEL env var"
        )

    if not resolved_url:
        raise JudgeConfigurationError(
            "Judge API URL not configured. Set via:\n"
            "  - palace config set judge_url <url>  (judge-specific)\n"
            "  - palace config set url <url>  (fallback)\n"
            "  - JUDGE_API_URL or OPENAI_LIKE_API_BASE_URL env var"
        )


class Judge:
    """LLM-based judge that extracts structured XML data from responses.

    The judge sends a prompt to an LLM and parses the response according to
    a specified tag structure. It automatically retries on parse failures.

    Args:
        judge_model: Model identifier (e.g., "gpt-4o", "claude-3-5-sonnet-latest").
            Ignored if config.model is set.
        judge_prompt: System prompt instructing the LLM how to format its response.
            Must specify the XML tag structure matching output_keywords.
        output_keywords: Specifies which XML tags to extract.
            As a list of strings: flat tags at root level, returns dict[str, str].
            As a dict: nested structure where values can be [] (leaf tag),
            ["a", "b"] (extract child tags), or {...} (recurse).
            Returns nested dict mirroring the input structure.
        url: API endpoint URL. Defaults to judge_url config, then falls back to url config.
            Ignored if config.url is set.
        token: API token. Defaults to judge_key config, then falls back to key config.
            Ignored if config.key is set.
        extra_params: Extra parameters for API calls. Ignored if config.extra_params is set.
        config: JudgeConfig object. If provided, its fields take precedence over individual params.

    Examples:
        >>> judge = Judge("gpt-4o", prompt, ["reasoning", "judgement"])
        >>> result = judge.judge("Evaluate this answer")
        >>> result["judgement"]
        'Correct'

        >>> judge = Judge("gpt-4o", prompt, {"quality": ["score", "explanation"]})
        >>> result = judge.judge("Rate this text")
        >>> result["quality"]["score"]
        '8'
    """

    def __init__(
        self,
        judge_model: str | None = None,
        judge_prompt: str = "",
        output_keywords: list[str] | dict[str, Any] = ["reasoning", "judgement"],
        url: str | None = None,
        token: str | None = None,
        extra_params: dict | None = None,
        config: JudgeConfig | None = None,
    ) -> None:
        self.judge_prompt = judge_prompt
        self.output_keywords = output_keywords

        # Resolve from config if provided, otherwise use individual params
        model = (config.model if config else None) or judge_model
        resolved_url = (config.url if config else None) or url or get_judge_url()
        resolved_token = (config.key if config else None) or token or get_judge_key()
        resolved_extra_params = (config.extra_params if config else None) or extra_params

        # Shared validation (also used by the evaluation preflight)
        validate_judge_config(model, resolved_url)

        self.judge_model = create_api_model(
            model,
            resolved_url,
            resolved_token,
            extra_params=resolved_extra_params,
        )

    def _parse_tag(self, content: str, tag: str) -> str:
        """Extract content of a single XML tag. Raises ValueError if not found."""
        match = re.search(rf"<{tag}>(.*?)</{tag}>", content, re.S)
        if not match:
            raise ValueError(f"Missing tag: <{tag}>")
        return match.group(1).strip()

    def _parse_recursive(self, content: str, spec: list | dict) -> dict:
        """Parse nested XML according to spec. Returns nested dict."""
        if isinstance(spec, list):
            if not spec:
                raise ValueError("Empty list spec should be handled by caller")
            result = {}
            for tag in spec:
                result[tag] = self._parse_tag(content, tag)
            return result

        result = {}
        for tag, children in spec.items():
            tag_content = self._parse_tag(content, tag)
            if children == []:
                result[tag] = tag_content
            elif isinstance(children, list):
                result[tag] = {}
                for child in children:
                    result[tag][child] = self._parse_tag(tag_content, child)
            else:
                result[tag] = self._parse_recursive(tag_content, children)
        return result

    def _parse_flat(self, content: str, keywords: list[str]) -> dict[str, str]:
        """Parse flat XML tags at root level."""
        result = {}
        for keyword in keywords:
            result[keyword] = self._parse_tag(content, keyword)
        return result

    async def judge(self, prompt: str, output_keywords: list[str] | dict[str, Any] | None = None) -> tuple[dict, dict]:
        """Send prompt to judge LLM and extract structured response.

        Args:
            prompt: The user prompt to evaluate.
            output_keywords: Optional per-call override of the tag structure
                this call should parse (same format as the constructor's
                output_keywords). Lets one shared judge instance serve
                callers with different response schemas — e.g. verify.py.

        Returns:
            (parsed_result, total_stats) where:
            - parsed_result: Extracted values. Structure matches output_keywords:
              flat dict[str, str] for list input, nested dict for dict input.
            - total_stats: Accumulated token and timing stats across all attempts:
              {"input_tokens": N|null, "output_tokens": M|null, "compute_seconds": T}

        Raises:
            ValueError: If parsing fails after max retries (5 attempts).
        """
        keywords = self.output_keywords if output_keywords is None else output_keywords
        conversation = []
        if self.judge_prompt:  # None or "" — an empty system message upsets some endpoints
            conversation.append({"role": "system", "content": self.judge_prompt})
        conversation.append({"role": "user", "content": prompt})

        max_attempts = 5
        total_input_tokens = 0
        total_output_tokens = 0
        total_compute_seconds = 0.0
        has_token_data = False

        for attempt in range(1, max_attempts + 1):
            judge_output, stats = await self.judge_model.generate(conversation)

            # Accumulate stats across retries
            if stats.get("input_tokens") is not None:
                total_input_tokens += stats["input_tokens"]
                has_token_data = True
            if stats.get("output_tokens") is not None:
                total_output_tokens += stats["output_tokens"]
            total_compute_seconds += stats.get("compute_seconds", 0.0)

            try:
                if isinstance(keywords, list):
                    parsed = self._parse_flat(judge_output, keywords)
                else:
                    parsed = self._parse_recursive(judge_output, keywords)

                total_stats = {
                    "input_tokens": total_input_tokens if has_token_data else None,
                    "output_tokens": total_output_tokens if has_token_data else None,
                    "compute_seconds": round(total_compute_seconds, 2),
                }
                return parsed, total_stats
            except ValueError as e:
                print(f"[bold yellow]{e}. Retrying ({attempt}/{max_attempts})...")

        raise ValueError(f"[bold red]Max attempts ({max_attempts}) exceeded. Could not parse judge output.")


class VerifyJudge:
    """Tasklist-facing handle for judge usage inside a verify.py.

    Injected into agentic verify() as the ``judge`` keyword. Exposes exactly
    one capability — ``judge()`` — so benchmark authors get a stable, minimal
    contract while the underlying wiring (Judge, model construction, retry
    policy) stays a palace-internal implementation detail.
    """

    def __init__(self, judge: Judge) -> None:
        if not isinstance(judge, Judge):
            raise TypeError(f"VerifyJudge wraps a Judge, got {type(judge).__name__}")
        self._judge = judge

    async def judge(self, prompt: str, output_keywords: list[str] | dict[str, Any] | None = None) -> tuple[dict, dict]:
        """Send prompt to the judge LLM and extract a structured response.

        Args:
            prompt: The user prompt to evaluate.
            output_keywords: Optional per-call tag structure to parse (same
                format as the Judge constructor's output_keywords).

        Returns:
            (parsed_result, stats) — stats carries input/output tokens and
            compute seconds; include it as metrics["judge"] in the verify
            result for token accounting.
        """
        return await self._judge.judge(prompt, output_keywords=output_keywords)
