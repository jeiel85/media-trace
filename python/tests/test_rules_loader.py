from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from mediatrace_worker.rules.loader import LoadedSiteRule, SiteRuleLoader
from mediatrace_worker.rules.models import SiteRule

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_RULE_PATH = REPO_ROOT / "contracts" / "site-rule.example.json"


def _rule_payload(
    *,
    rule_id: str,
    priority: int = 0,
    host_patterns: list[str] | None = None,
    enabled: bool = True,
) -> dict[str, object]:
    return {
        "schemaVersion": 1,
        "id": rule_id,
        "version": "1.0.0",
        "priority": priority,
        "hostPatterns": host_patterns if host_patterns is not None else ["example.com"],
        "enabled": enabled,
    }


def test_site_rule_round_trips_the_canonical_example_unchanged() -> None:
    raw_text = EXAMPLE_RULE_PATH.read_text(encoding="utf-8")
    expected = json.loads(raw_text)

    rule = SiteRule.model_validate_json(raw_text)

    assert rule.model_dump(mode="json") == expected


def test_site_rule_requires_schema_version_field() -> None:
    payload = _rule_payload(rule_id="missing-schema-version")
    del payload["schemaVersion"]

    with pytest.raises(ValidationError, match="schemaVersion"):
        SiteRule.model_validate(payload)


def test_load_all_reports_valid_and_malformed_files_independently(tmp_path: Path) -> None:
    valid_path = tmp_path / "valid.json"
    valid_path.write_text(
        json.dumps(_rule_payload(rule_id="valid-rule")), encoding="utf-8"
    )
    malformed_path = tmp_path / "malformed.json"
    malformed_path.write_text("{not valid json", encoding="utf-8")

    loaded = SiteRuleLoader(root=tmp_path).load_all()

    assert len(loaded) == 2
    by_path = {Path(item.source_path).name: item for item in loaded}

    valid_entry = by_path["valid.json"]
    assert valid_entry.rule is not None
    assert valid_entry.rule.id == "valid-rule"
    assert valid_entry.validation_error is None

    malformed_entry = by_path["malformed.json"]
    assert malformed_entry.rule is None
    assert malformed_entry.validation_error is not None


def test_load_all_nonexistent_root_returns_empty_list_without_raising(
    tmp_path: Path,
) -> None:
    loader = SiteRuleLoader(root=tmp_path / "does-not-exist")

    assert loader.load_all() == []


def test_load_all_sorts_valid_rules_by_priority_desc_then_id(tmp_path: Path) -> None:
    (tmp_path / "a.json").write_text(
        json.dumps(_rule_payload(rule_id="rule-low", priority=10)), encoding="utf-8"
    )
    (tmp_path / "b.json").write_text(
        json.dumps(_rule_payload(rule_id="rule-high", priority=50)), encoding="utf-8"
    )

    loaded = SiteRuleLoader(root=tmp_path).load_all()

    assert [item.rule.id for item in loaded if item.rule is not None] == [
        "rule-high",
        "rule-low",
    ]


def test_rules_for_url_filters_by_enabled_and_host_substring_sorted_by_priority(
    tmp_path: Path,
) -> None:
    (tmp_path / "high.json").write_text(
        json.dumps(
            _rule_payload(rule_id="rule-high", priority=50, host_patterns=["example.com"])
        ),
        encoding="utf-8",
    )
    (tmp_path / "low.json").write_text(
        json.dumps(
            _rule_payload(rule_id="rule-low", priority=10, host_patterns=["example.com"])
        ),
        encoding="utf-8",
    )
    (tmp_path / "other-host.json").write_text(
        json.dumps(
            _rule_payload(rule_id="rule-other", priority=100, host_patterns=["other.com"])
        ),
        encoding="utf-8",
    )
    (tmp_path / "disabled.json").write_text(
        json.dumps(
            _rule_payload(
                rule_id="rule-disabled",
                priority=5,
                host_patterns=["example.com"],
                enabled=False,
            )
        ),
        encoding="utf-8",
    )

    loader = SiteRuleLoader(root=tmp_path)
    loaded = loader.load_all()

    matches = loader.rules_for_url(loaded, "https://sub.example.com/watch/1")

    assert [rule.id for rule in matches] == ["rule-high", "rule-low"]


def test_load_all_does_not_deduplicate_reused_ids_across_files(tmp_path: Path) -> None:
    (tmp_path / "dup1.json").write_text(
        json.dumps(_rule_payload(rule_id="same-id", priority=1)), encoding="utf-8"
    )
    (tmp_path / "dup2.json").write_text(
        json.dumps(_rule_payload(rule_id="same-id", priority=2)), encoding="utf-8"
    )

    loaded = SiteRuleLoader(root=tmp_path).load_all()

    assert len(loaded) == 2
    assert all(isinstance(item, LoadedSiteRule) and item.rule is not None for item in loaded)
    assert [item.rule.id for item in loaded if item.rule is not None] == ["same-id", "same-id"]
