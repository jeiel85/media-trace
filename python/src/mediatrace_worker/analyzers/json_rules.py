"""Bounded JSON parsing and JMESPath rule evaluation.

Pure-logic primitives for GOAL 11's declarative site-rule engine. No network
I/O happens here: callers are responsible for fetching bytes (e.g. via
``mediatrace_worker.http.fetch.bounded_fetch``) and decoding them to text
before handing that text to :func:`parse_bounded_json`.

Both entry points treat their inputs as potentially attacker-influenced (page
content, declarative rule expressions) and never let a raw third-party
exception escape: every failure is normalized to :class:`JsonRuleError` with a
short, bounded message.
"""

from __future__ import annotations

from typing import Any

import jmespath
import orjson
from jmespath.exceptions import JMESPathError

MAX_EXPRESSION_LENGTH = 1024
_MAX_ERROR_MESSAGE_LENGTH = 200


class JsonRuleError(ValueError):
    """Raised when bounded JSON parsing or JMESPath evaluation fails safely."""


def parse_bounded_json(text: str, *, max_bytes: int) -> Any:
    """Parse ``text`` as JSON, rejecting oversized or malformed input.

    Raises:
        JsonRuleError: if the UTF-8 encoded size of ``text`` exceeds
            ``max_bytes`` (parsing is not attempted in that case), or if
            ``text`` is not valid JSON.
    """
    encoded_length = len(text.encode("utf-8"))
    if encoded_length > max_bytes:
        raise JsonRuleError(
            f"JSON payload exceeds max_bytes limit ({encoded_length} > {max_bytes})"
        )
    try:
        return orjson.loads(text)
    except orjson.JSONDecodeError as exc:
        message = f"JSON parse failed: {type(exc).__name__} at char {exc.pos}"
        raise JsonRuleError(message[:_MAX_ERROR_MESSAGE_LENGTH]) from exc


def evaluate_jmespath(data: Any, expression: str) -> Any:
    """Compile ``expression`` and search ``data``, returning the match or ``None``.

    Raises:
        JsonRuleError: if ``expression`` exceeds :data:`MAX_EXPRESSION_LENGTH`,
            fails to compile, or fails during evaluation against ``data``.
    """
    if len(expression) > MAX_EXPRESSION_LENGTH:
        raise JsonRuleError(
            f"JMESPath expression exceeds max length ({len(expression)} > {MAX_EXPRESSION_LENGTH})"
        )
    try:
        compiled = jmespath.compile(expression)
        return compiled.search(data)
    except JMESPathError as exc:
        message = f"JMESPath evaluation failed: {type(exc).__name__}"
        raise JsonRuleError(message[:_MAX_ERROR_MESSAGE_LENGTH]) from exc
