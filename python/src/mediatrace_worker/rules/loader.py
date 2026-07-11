"""Loads declarative site rules from disk (no persistence - the C# host owns that).

Reads every ``*.json`` file directly under :func:`rules_root`, validates each
against :class:`~mediatrace_worker.rules.models.SiteRule`, and reports one
:class:`LoadedSiteRule` per file. A rule that fails validation is reported
with its error rather than dropped, so a Site Rules UI can surface it
(docs/design/10-ui-ux-specification.md section 5: "show validation errors").
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import ValidationError

from mediatrace_worker.rules.models import SiteRule

MAX_RULE_FILE_BYTES = 256 * 1024
_MAX_ERROR_MESSAGE_LENGTH = 200


class RuleLoaderError(ValueError):
    """Raised when the site-rule root directory cannot be resolved."""


def rules_root() -> Path:
    """The per-user directory the host materializes declarative site rules under.

    Both processes derive this identically from the inherited LOCALAPPDATA
    environment variable - not platformdirs' app-author nesting (used elsewhere
    for browser profiles), which is Python-only and not guaranteed to match a
    parallel .NET implementation. See docs/design/09-storage-security-privacy.md
    section 1 for the host-side directory layout that must agree on this exact
    path byte-for-byte.
    """
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        raise RuleLoaderError("LOCALAPPDATA is not set in the worker's environment")
    return Path(base) / "MediaTrace" / "Rules"


@dataclass(frozen=True, slots=True)
class LoadedSiteRule:
    """One rule file's load outcome - exactly one of ``rule``/``validation_error`` is set."""

    rule: SiteRule | None
    source_path: str
    validation_error: str | None
    loaded_at_utc: datetime

    def __post_init__(self) -> None:
        if (self.rule is None) == (self.validation_error is None):
            raise ValueError("exactly one of rule or validation_error must be set")


def _invalid(path: Path, message: str, *, now: datetime) -> LoadedSiteRule:
    return LoadedSiteRule(
        rule=None,
        source_path=str(path),
        validation_error=message[:_MAX_ERROR_MESSAGE_LENGTH],
        loaded_at_utc=now,
    )


def _sort_key(item: LoadedSiteRule) -> tuple[int, int, str]:
    if item.rule is not None:
        return (0, -item.rule.priority, item.rule.id)
    return (1, 0, item.source_path)


class SiteRuleLoader:
    def __init__(self, root: Path | None = None) -> None:
        self._root = root if root is not None else rules_root()

    def load_all(self) -> list[LoadedSiteRule]:
        if not self._root.is_dir():
            return []

        loaded = [self._load_one(path) for path in sorted(self._root.glob("*.json"))]
        return sorted(loaded, key=_sort_key)

    def _load_one(self, path: Path) -> LoadedSiteRule:
        now = datetime.now(UTC)
        try:
            with path.open("rb") as handle:
                data = handle.read(MAX_RULE_FILE_BYTES + 1)
        except OSError as exc:
            return _invalid(path, f"failed to read rule file: {exc}", now=now)

        if len(data) > MAX_RULE_FILE_BYTES:
            return _invalid(
                path, f"rule file exceeds {MAX_RULE_FILE_BYTES} byte limit", now=now
            )

        try:
            payload = json.loads(data)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            return _invalid(path, f"invalid JSON: {exc}", now=now)

        try:
            rule = SiteRule.model_validate(payload)
        except ValidationError as exc:
            return _invalid(path, str(exc), now=now)

        return LoadedSiteRule(
            rule=rule, source_path=str(path), validation_error=None, loaded_at_utc=now
        )

    def rules_for_url(self, loaded: list[LoadedSiteRule], url: str) -> list[SiteRule]:
        host = urlsplit(url).hostname
        if not host:
            return []

        matches: list[SiteRule] = []
        for item in loaded:
            if item.rule is None or not item.rule.enabled:
                continue
            for pattern in item.rule.hostPatterns:
                if pattern in host:
                    matches.append(item.rule)
                    break
        return matches
