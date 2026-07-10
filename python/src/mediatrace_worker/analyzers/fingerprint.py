from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from mediatrace_worker.adapters.base import MediaCandidate


def _normalized_identity_url(url: str) -> str:
    """A stable identity key for a URL: lowercased scheme/host, path as-is, query as-is.

    This is deliberately NOT the same as security.redaction.redact_url (which discards
    query values for output safety) - fingerprinting needs a *comparable* key, not a
    *safe-to-display* one, and never leaves this process.
    """
    parts = urlsplit(url)
    host = (parts.hostname or "").casefold()
    if parts.port is not None:
        host = f"{host}:{parts.port}"
    return urlunsplit((parts.scheme.casefold(), host, parts.path, parts.query, ""))


@dataclass(frozen=True, slots=True)
class CandidateGroup:
    """One or more raw per-engine MediaCandidate objects believed to be the same source.

    ``members`` preserves every contributing MediaCandidate (blueprint §8: "every
    merged candidate preserves all engine evidence"); nothing is discarded by merging.
    """

    members: tuple[MediaCandidate, ...]
    merge_rule: str

    @property
    def engines(self) -> frozenset[str]:
        return frozenset(candidate.engine for candidate in self.members)

    @property
    def primary(self) -> MediaCandidate:
        """The first member, used where a single representative value is needed."""
        return self.members[0]


def _initial_bucket_key(candidate: MediaCandidate) -> str:
    """A deterministic key grouping formats that are variants of the same source.

    - HLS/DASH variants that share a manifest are one source: keyed by manifestUrl.
    - A single yt-dlp extraction of one page is one source even though yt-dlp reports
      each quality as a separate MediaCandidate with no shared manifestUrl: coalesced
      under one constant key per engine.
    - Everything else (streamlink stream qualities, static-html/browser-observed
      direct URLs) has no natural "same source, different quality" grouping signal
      available yet, so each distinct URL is its own bucket; MT-070's cross-engine
      dedup pass below still merges these across engines when the URLs coincide.
    """
    if candidate.manifestUrl is not None:
        return f"manifest:{_normalized_identity_url(str(candidate.manifestUrl))}"
    if candidate.engine == "yt-dlp":
        return "yt-dlp:single-extraction"
    return f"url:{candidate.engine}:{_normalized_identity_url(str(candidate.sourceUrl))}"


def _group_source_urls(group: tuple[MediaCandidate, ...]) -> frozenset[str]:
    return frozenset(_normalized_identity_url(str(c.sourceUrl)) for c in group)


def build_candidate_groups(candidates: list[MediaCandidate]) -> list[CandidateGroup]:
    """Deterministically fingerprint and merge raw candidates into CandidateGroups.

    Two passes:
    1. Bucket by :func:`_initial_bucket_key` (same-source variant grouping).
    2. Merge buckets from *different* engines that share at least one exact
       normalized sourceUrl - the cross-engine dedup blueprint §8 describes (e.g.
       yt-dlp and Streamlink both resolving the identical HLS URL). Title/label
       similarity is never used as a merge signal (RapidFuzz is reserved for a
       secondary display-ranking feature, not identity).
    """
    buckets: dict[str, list[MediaCandidate]] = defaultdict(list)
    bucket_order: list[str] = []
    for candidate in candidates:
        key = _initial_bucket_key(candidate)
        if key not in buckets:
            bucket_order.append(key)
        buckets[key].append(candidate)

    groups: list[tuple[tuple[MediaCandidate, ...], str]] = [
        (tuple(buckets[key]), "same-source variant grouping") for key in bucket_order
    ]

    merged = True
    while merged:
        merged = False
        for i in range(len(groups)):
            group_i, rule_i = groups[i]
            urls_i = _group_source_urls(group_i)
            for j in range(i + 1, len(groups)):
                group_j, _rule_j = groups[j]
                if group_i and group_j and group_i[0].engine == group_j[0].engine:
                    continue
                if urls_i.isdisjoint(_group_source_urls(group_j)):
                    continue
                combined = group_i + group_j
                combined_rule = (
                    rule_i
                    if rule_i == "cross-engine sourceUrl match"
                    else "cross-engine sourceUrl match"
                )
                groups[i] = (combined, combined_rule)
                del groups[j]
                merged = True
                break
            if merged:
                break

    return [CandidateGroup(members=members, merge_rule=rule) for members, rule in groups]
