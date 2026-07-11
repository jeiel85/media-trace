"""Bounded HTML parsing and CSS-selector rule evaluation.

Pure-logic primitives for GOAL 11's declarative site-rule engine. No network
I/O happens here: callers are responsible for fetching bytes (e.g. via
``mediatrace_worker.http.fetch.bounded_fetch``) and decoding them to text
before handing that text to :func:`parse_bounded_html`.

Both entry points treat their inputs as potentially attacker-influenced (page
content, declarative rule expressions) and never let a raw third-party
exception escape: every failure is normalized to :class:`CssRuleError` with a
short, bounded message.
"""

from __future__ import annotations

from selectolax.lexbor import LexborHTMLParser, SelectolaxError

MAX_SELECTOR_LENGTH = 500
_MAX_ERROR_MESSAGE_LENGTH = 200


class CssRuleError(ValueError):
    """Raised when bounded HTML parsing or CSS selector evaluation fails safely."""


def parse_bounded_html(text: str, *, max_bytes: int) -> LexborHTMLParser:
    """Parse ``text`` as HTML, rejecting oversized or unparseable input.

    Raises:
        CssRuleError: if the UTF-8 encoded size of ``text`` exceeds
            ``max_bytes`` (parsing is not attempted in that case), or if
            ``text`` cannot be parsed as HTML.
    """
    encoded_length = len(text.encode("utf-8"))
    if encoded_length > max_bytes:
        raise CssRuleError(
            f"HTML payload exceeds max_bytes limit ({encoded_length} > {max_bytes})"
        )
    try:
        return LexborHTMLParser(text)
    except SelectolaxError as exc:
        message = f"HTML parse failed: {type(exc).__name__}"
        raise CssRuleError(message[:_MAX_ERROR_MESSAGE_LENGTH]) from exc


def evaluate_css_selector(
    parser: LexborHTMLParser, selector: str, attribute: str
) -> str | None:
    """Run ``selector`` against ``parser`` and return the first match's ``attribute``.

    Only the first matched node is inspected. Returns ``None`` if no node
    matched or the matched node does not have ``attribute`` set.

    Raises:
        CssRuleError: if ``selector`` exceeds :data:`MAX_SELECTOR_LENGTH` or
            fails to compile/evaluate.
    """
    if len(selector) > MAX_SELECTOR_LENGTH:
        raise CssRuleError(
            f"CSS selector exceeds max length ({len(selector)} > {MAX_SELECTOR_LENGTH})"
        )
    try:
        nodes = parser.css(selector)
    except SelectolaxError as exc:
        message = f"CSS selector evaluation failed: {type(exc).__name__}"
        raise CssRuleError(message[:_MAX_ERROR_MESSAGE_LENGTH]) from exc
    if not nodes:
        return None
    return nodes[0].attributes.get(attribute)
