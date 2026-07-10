from __future__ import annotations

import orjson
import pytest

from mediatrace_worker.analyzers.json_rules import (
    MAX_EXPRESSION_LENGTH,
    JsonRuleError,
    evaluate_jmespath,
    parse_bounded_json,
)

SITE_API_FIXTURE = {
    "status": "ok",
    "data": {
        "video": {
            "id": "abc123",
            "title": "Sample Clip",
            "sources": [
                {"quality": "1080p", "url": "https://cdn.example.com/1080p.mp4"},
                {"quality": "720p", "url": "https://cdn.example.com/720p.mp4"},
            ],
            "media": {"primaryUrl": "https://cdn.example.com/master.m3u8"},
        }
    },
}


class TestParseBoundedJson:
    def test_valid_json_parses_correctly(self) -> None:
        text = orjson.dumps(SITE_API_FIXTURE).decode("utf-8")
        result = parse_bounded_json(text, max_bytes=1024 * 1024)
        assert result == SITE_API_FIXTURE

    def test_oversized_json_raises_without_parsing(self) -> None:
        text = orjson.dumps({"a": "x" * 1000}).decode("utf-8")
        with pytest.raises(JsonRuleError, match="exceeds max_bytes"):
            parse_bounded_json(text, max_bytes=10)

    def test_oversized_json_uses_utf8_byte_length_not_char_length(self) -> None:
        # multi-byte characters must be counted by encoded byte size, not len(text)
        text = '{"a": "éééé"}'
        assert len(text) < len(text.encode("utf-8"))
        with pytest.raises(JsonRuleError, match="exceeds max_bytes"):
            parse_bounded_json(text, max_bytes=len(text) - 1)

    def test_malformed_json_raises_json_rule_error(self) -> None:
        with pytest.raises(JsonRuleError) as exc_info:
            parse_bounded_json("{not valid json", max_bytes=1024)
        assert len(str(exc_info.value)) <= 200

    def test_malformed_json_error_does_not_leak_raw_text(self) -> None:
        canary_marker = "canary-marker-should-not-appear-in-error"
        with pytest.raises(JsonRuleError) as exc_info:
            parse_bounded_json(f"not json at all {canary_marker}", max_bytes=1024)
        assert canary_marker not in str(exc_info.value)

    def test_empty_string_raises_json_rule_error(self) -> None:
        with pytest.raises(JsonRuleError):
            parse_bounded_json("", max_bytes=1024)


class TestEvaluateJmespath:
    def test_extracts_nested_media_url(self) -> None:
        result = evaluate_jmespath(SITE_API_FIXTURE, "data.video.media.primaryUrl")
        assert result == "https://cdn.example.com/master.m3u8"

    def test_extracts_from_array_projection(self) -> None:
        result = evaluate_jmespath(
            SITE_API_FIXTURE, "data.video.sources[?quality=='1080p'].url | [0]"
        )
        assert result == "https://cdn.example.com/1080p.mp4"

    def test_invalid_expression_raises_json_rule_error(self) -> None:
        with pytest.raises(JsonRuleError):
            evaluate_jmespath(SITE_API_FIXTURE, "a.[")

    def test_invalid_expression_does_not_leak_raw_jmespath_exception(self) -> None:
        import jmespath.exceptions

        with pytest.raises(JsonRuleError):
            try:
                evaluate_jmespath(SITE_API_FIXTURE, "a.[")
            except jmespath.exceptions.JMESPathError:
                pytest.fail("raw jmespath exception leaked to caller")
            except JsonRuleError:
                raise

    def test_oversized_expression_rejected_before_evaluation(self) -> None:
        expression = "a" * (MAX_EXPRESSION_LENGTH + 1)
        with pytest.raises(JsonRuleError, match="exceeds max length"):
            evaluate_jmespath(SITE_API_FIXTURE, expression)

    def test_non_matching_path_returns_none(self) -> None:
        result = evaluate_jmespath(SITE_API_FIXTURE, "data.video.nonexistent.field")
        assert result is None

    def test_runtime_type_error_raises_json_rule_error(self) -> None:
        # length() requires a string/array/object; passing a number is a
        # runtime (not parse-time) JMESPath type error.
        with pytest.raises(JsonRuleError):
            evaluate_jmespath({"n": 5}, "length(n)")
