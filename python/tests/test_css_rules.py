from __future__ import annotations

import pytest

from mediatrace_worker.analyzers.css_rules import (
    MAX_SELECTOR_LENGTH,
    CssRuleError,
    evaluate_css_selector,
    parse_bounded_html,
)

VIDEO_PAGE_FIXTURE = """
<html>
<body>
<div class="player">
<video id="main-video" poster="/poster.jpg">
<source src="https://cdn.example.com/1080p.mp4" type="video/mp4">
<source src="https://cdn.example.com/720p.mp4" type="video/mp4">
</video>
</div>
</body>
</html>
"""


class TestParseBoundedHtml:
    def test_valid_html_parses_correctly(self) -> None:
        parser = parse_bounded_html(VIDEO_PAGE_FIXTURE, max_bytes=1024 * 1024)
        assert len(parser.css("video source")) == 2

    def test_oversized_html_raises_without_parsing(self) -> None:
        text = f"<div>{'x' * 1000}</div>"
        with pytest.raises(CssRuleError, match="exceeds max_bytes"):
            parse_bounded_html(text, max_bytes=10)

    def test_oversized_html_uses_utf8_byte_length_not_char_length(self) -> None:
        # multi-byte characters must be counted by encoded byte size, not len(text)
        text = "<div>éééé</div>"
        assert len(text) < len(text.encode("utf-8"))
        with pytest.raises(CssRuleError, match="exceeds max_bytes"):
            parse_bounded_html(text, max_bytes=len(text) - 1)

    def test_empty_string_parses_correctly(self) -> None:
        parser = parse_bounded_html("", max_bytes=1024)
        assert parser.css("video") == []


class TestEvaluateCssSelector:
    def test_extracts_source_src_attribute(self) -> None:
        parser = parse_bounded_html(VIDEO_PAGE_FIXTURE, max_bytes=1024 * 1024)
        result = evaluate_css_selector(parser, "video source", "src")
        assert result == "https://cdn.example.com/1080p.mp4"

    def test_returns_only_first_matched_node(self) -> None:
        parser = parse_bounded_html(VIDEO_PAGE_FIXTURE, max_bytes=1024 * 1024)
        result = evaluate_css_selector(parser, "source", "src")
        # two <source> nodes match; only the first one's src must be returned
        assert result == "https://cdn.example.com/1080p.mp4"
        assert result != "https://cdn.example.com/720p.mp4"

    def test_malformed_selector_raises_css_rule_error(self) -> None:
        parser = parse_bounded_html(VIDEO_PAGE_FIXTURE, max_bytes=1024 * 1024)
        with pytest.raises(CssRuleError) as exc_info:
            evaluate_css_selector(parser, "video source[", "src")
        assert len(str(exc_info.value)) <= 200

    def test_malformed_selector_error_does_not_leak_raw_selector(self) -> None:
        canary_marker = "canary-marker-should-not-appear-in-error"
        parser = parse_bounded_html(VIDEO_PAGE_FIXTURE, max_bytes=1024 * 1024)
        with pytest.raises(CssRuleError) as exc_info:
            evaluate_css_selector(parser, f"video source[{canary_marker}", "src")
        assert canary_marker not in str(exc_info.value)

    def test_malformed_selector_error_does_not_leak_html_text(self) -> None:
        canary_marker = "canary-marker-should-not-appear-in-error"
        html = f"<div data-canary='{canary_marker}'></div>"
        parser = parse_bounded_html(html, max_bytes=1024 * 1024)
        with pytest.raises(CssRuleError) as exc_info:
            evaluate_css_selector(parser, "div[", "data-canary")
        assert canary_marker not in str(exc_info.value)

    def test_oversized_selector_rejected_before_evaluation(self) -> None:
        parser = parse_bounded_html(VIDEO_PAGE_FIXTURE, max_bytes=1024 * 1024)
        selector = "a" * (MAX_SELECTOR_LENGTH + 1)
        with pytest.raises(CssRuleError, match="exceeds max length"):
            evaluate_css_selector(parser, selector, "src")

    def test_no_matching_node_returns_none(self) -> None:
        parser = parse_bounded_html(VIDEO_PAGE_FIXTURE, max_bytes=1024 * 1024)
        result = evaluate_css_selector(parser, "audio", "src")
        assert result is None

    def test_matching_node_without_attribute_returns_none(self) -> None:
        parser = parse_bounded_html(VIDEO_PAGE_FIXTURE, max_bytes=1024 * 1024)
        result = evaluate_css_selector(parser, "video", "src")
        assert result is None
