from __future__ import annotations

from dataclasses import dataclass

from mediatrace_worker.analyzers.contracts import AnalyzerEvidence
from mediatrace_worker.analyzers.fingerprint import CandidateGroup

# Must exactly match contracts/enum-registry-v1.json's protectionStatuses.
PROTECTION_NONE = "None"
PROTECTION_SUSPECTED_ENCRYPTED = "SuspectedEncrypted"
PROTECTION_HLS_KEY_DECLARED = "HlsKeyDeclared"
PROTECTION_DASH_CONTENT_PROTECTION = "DashContentProtection"
PROTECTION_EME_API_OBSERVED = "EmeApiObserved"
PROTECTION_ENCRYPTED_MEDIA_EVENT_OBSERVED = "EncryptedMediaEventObserved"
PROTECTION_LICENSE_REQUEST_OBSERVED = "LicenseRequestObserved"
PROTECTION_UNKNOWN_PROTECTED = "UnknownProtected"

_BROWSER_SIGNAL_PRIORITY = (
    PROTECTION_LICENSE_REQUEST_OBSERVED,
    PROTECTION_ENCRYPTED_MEDIA_EVENT_OBSERVED,
    PROTECTION_EME_API_OBSERVED,
)


@dataclass(frozen=True, slots=True)
class ProtectionAssessment:
    status: str
    blocked: bool
    reason: str | None


def _browser_protection_statuses(page_evidence: list[AnalyzerEvidence]) -> frozenset[str]:
    statuses: set[str] = set()
    for item in page_evidence:
        if item.engine != "browser" or item.kind != "protection.signal":
            continue
        status = item.fields.get("protectionStatus")
        if isinstance(status, str):
            statuses.add(status)
    return frozenset(statuses)


def assess_protection(
    group: CandidateGroup,
    page_evidence: list[AnalyzerEvidence],
) -> ProtectionAssessment:
    """Determine a CandidateGroup's ProtectionStatus and whether it must be blocked.

    HLS/DASH protection is already resolved per-candidate (MediaCandidate.protected)
    by their adapters (they emitted a key/ContentProtection declaration for this exact
    manifest) - that is the most specific, certain signal and takes priority.

    Browser evidence (EME API presence, encrypted/needkey DOM events, a heuristic
    license-request URL match) is page-wide, not tied to a specific candidate: it
    cannot say *which* candidate on the page is protected, only that the page showed
    protection activity. Applying it to every candidate group found on that page is a
    deliberately conservative default - a false "suspected protected" is a UX
    inconvenience, a missed real protection signal is a policy violation.
    """
    if any(member.protected and member.engine == "hls" for member in group.members):
        return ProtectionAssessment(
            status=PROTECTION_HLS_KEY_DECLARED,
            blocked=True,
            reason="an active EXT-X-KEY was declared for this HLS manifest",
        )
    if any(member.protected and member.engine == "dash" for member in group.members):
        return ProtectionAssessment(
            status=PROTECTION_DASH_CONTENT_PROTECTION,
            blocked=True,
            reason="a ContentProtection element was declared for this DASH manifest",
        )

    browser_statuses = _browser_protection_statuses(page_evidence)
    for status in _BROWSER_SIGNAL_PRIORITY:
        if status in browser_statuses:
            return ProtectionAssessment(
                status=status,
                blocked=True,
                reason=f"browser observed {status} on the analyzed page",
            )

    if any(member.protected for member in group.members):
        return ProtectionAssessment(
            status=PROTECTION_SUSPECTED_ENCRYPTED,
            blocked=True,
            reason="the source engine flagged this candidate as protected",
        )

    return ProtectionAssessment(status=PROTECTION_NONE, blocked=False, reason=None)
