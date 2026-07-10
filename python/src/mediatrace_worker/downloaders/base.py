from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mediatrace_worker.analyzers.contracts import AnalyzerEvidence


@dataclass(frozen=True, slots=True)
class DownloadContext:
    """Fully-resolved parameters one download engine attempt needs to run.

    Built once, up front, by protocol/server.py after redeeming every secret
    lease in a ``download.start`` request (core/leases.py) - individual engines
    never touch leases.py themselves, they only ever see plain values.
    """

    operation_id: str
    job_directory: Path
    temporary_relative_file_name: str
    url: str
    format_selector: str | None
    headers: dict[str, str]
    timeout_seconds: int

    @property
    def output_path(self) -> Path:
        return self.job_directory / self.temporary_relative_file_name


class DownloadEngineError(Exception):
    """Raised by a download engine on fatal failure; ends the operation.

    ``code`` must be one of the typed codes from
    docs/design/11-errors-observability.md (DL-*, MEDIA-*, EXT-*, HTTP-*,
    SEC-*, TOOL-*) - never a raw third-party exception message standing in for
    a code. ``is_retryable`` communicates whether the *same* plan is worth
    reattempting (e.g. a transient network error) versus needing a fresh
    analysis (DL-003: signed resource expired).
    """

    def __init__(self, code: str, message: str, *, is_retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.is_retryable = is_retryable


class BaseDownloadEngine(ABC):
    """One execution strategy for ``download.start`` (Httpx/YtDlp/Streamlink/Ffmpeg).

    Mirrors adapters/base.py's BaseAnalyzerAdapter shape deliberately, but is a
    separate hierarchy: a download engine executes exactly one plan to exactly
    one output file, it does not discover/rank multiple candidates.
    """

    engine_id: str

    @abstractmethod
    def execute(self, context: DownloadContext) -> AsyncIterator[AnalyzerEvidence]:
        """Downloads into ``context.output_path``, yielding progress evidence.

        Must raise :class:`DownloadEngineError` (not return/yield a failure
        marker) on fatal failure - the caller is responsible for turning that
        into the operation's terminal ``download.failed`` event. A successful
        run's last yielded evidence must have kind ``"download.completed"``.
        """

    def progress_evidence(
        self,
        *,
        bytes_downloaded: int,
        total_bytes: int | None = None,
        rate_per_second: float | None = None,
    ) -> AnalyzerEvidence:
        return AnalyzerEvidence(
            engine=self.engine_id,
            kind="download.progress",
            fields={
                "bytesDownloaded": bytes_downloaded,
                "totalBytes": total_bytes,
                "ratePerSecond": rate_per_second,
            },
        )

    def completed_evidence(
        self, *, size_bytes: int, extra: dict[str, Any] | None = None
    ) -> AnalyzerEvidence:
        fields: dict[str, Any] = {"sizeBytes": size_bytes}
        if extra:
            fields.update(extra)
        return AnalyzerEvidence(engine=self.engine_id, kind="download.completed", fields=fields)
