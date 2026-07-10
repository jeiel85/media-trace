# 11. Errors and Observability

## Error envelope

Errors contain code, safe message, stage, retry class, engine, correlation/operation IDs and bounded redacted detail. Third-party exception text is never shown raw.

| Code | Meaning |
|---|---|
| URL-001 | invalid root URL |
| URL-002 | forbidden URL scheme |
| RPC-001 | worker start failure |
| RPC-002 | handshake mismatch |
| RPC-003 | malformed frame |
| RPC-004 | frame too large |
| RPC-005 | operation timeout |
| RPC-006 | worker crashed |
| RPC-007 | inventory mismatch |
| PY-001 | Python package initialization failure |
| PY-002 | plugin rejected |
| PY-003 | plugin timeout |
| EXT-001 | yt-dlp recoverable extraction failure |
| EXT-002 | Streamlink recoverable extraction failure |
| EXT-003 | all extractors exhausted |
| HTTP-001 | controlled fetch timeout |
| HTTP-002 | response limit exceeded |
| HTML-001 | static parse failure |
| HLS-001 | invalid HLS manifest |
| HLS-002 | encrypted HLS blocked |
| DASH-001 | invalid DASH manifest |
| DASH-002 | protected DASH blocked |
| BROWSER-001 | browser launch failure |
| BROWSER-002 | browser session interrupted |
| BROWSER-003 | protected media detected |
| DL-001 | download engine failed |
| DL-002 | range resume invalid |
| DL-003 | signed resource expired |
| MEDIA-001 | FFmpeg failed |
| MEDIA-002 | FFprobe validation failed |
| SEC-001 | secret lease failure |
| SEC-002 | redaction policy violation |
| TOOL-001 | external tool missing |
| TOOL-002 | hash mismatch |
| OSS-001 | dependency license unresolved |
| OSS-002 | vulnerability gate failed |

## Local observability

The host logs state transitions and worker lifecycle. The worker logs engine/stage/timing and redacted error codes to stderr. Raw protocol payloads and browser bodies are never logged. Diagnostic snapshots include versions, capabilities, selected engine, timings and redacted evidence counts.
