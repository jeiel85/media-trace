# 07. Download Pipeline

## 1. Ownership

The .NET host owns queue state and immutable `DownloadPlan`. The Python worker executes one plan and emits progress. The host validates the final result, moves/registers the file and persists history.

## 2. Engine selection

| Input | Preferred engine | Fallback |
|---|---|---|
| direct file with safe range support | HTTPX downloader | yt-dlp |
| yt-dlp-owned extractor result | yt-dlp API | FFmpeg when plan proves direct manifest compatibility |
| Streamlink live/plugin result | Streamlink API | FFmpeg |
| plain HLS/DASH manifest | FFmpeg | yt-dlp generic |
| separate video/audio | yt-dlp or FFmpeg mux | none unless explicit transcode enabled |

The selected engine and rationale are stored in the plan.

## 3. HTTPX downloader

- streamed async response;
- `.part` file and atomic finalization;
- Range/If-Range only after validator evidence;
- ETag/Last-Modified comparison;
- maximum redirect and response limits;
- per-host concurrency and rate reporting;
- no automatic retry of authentication or signed-URL failures.

## 4. yt-dlp execution

Use the embedded Python API with progress hooks and postprocessor hooks. No user configuration is loaded. Options are generated from typed plan fields, not free-form CLI text.

## 5. Streamlink execution

Use Streamlink stream objects only inside the worker. Recording uses its supported stream reader/CLI-equivalent behavior with bounded buffers and normalized progress. Unsupported pause is not exposed.

## 6. FFmpeg/FFprobe

FFmpeg remains an external allowlisted binary. The worker constructs an argument list, launches without shell, captures bounded logs and terminates the process tree on cancellation. FFprobe JSON validates duration, streams, codec/container and nonzero output.

## 7. Secret context

The plan contains a secret reference, not raw headers/cookies. The host materializes a short-lived, purpose-bound ACL-restricted file lease and sends only its descriptor. The worker deletes the lease after one operation and never includes the lease contents in errors.

## 8. Completion transaction

1. Worker reports execution success with temp output and FFprobe summary.
2. Host revalidates expected job/output association.
3. Host resolves collision and atomically moves when possible.
4. Host persists completed job and library item in one transaction.
5. Temp directory is cleaned best-effort.

## v4.0 private-v1 execution boundary

Canonical engine IDs are `Httpx`, `YtDlp`, `Streamlink` and `Ffmpeg`. `FreshSourcePolicy` is mandatory. Raw credentials are transferred only through an ACL-restricted file lease descriptor; the undefined secret-frame alternative is removed.

The worker writes exclusively into a host-created job directory. The host then FFprobes, validates filename/path/reparse-point and file identity rules, and performs an exclusive final move. FFmpeg and FFprobe receive a plan-specific minimal `-protocol_whitelist`; remote content can never activate `concat`, `concatf`, `subfile`, `pipe`, `data`, `file`, SMB, SSH or FTP. `file` is permitted only for host-created local manifests and validated job-root files.
