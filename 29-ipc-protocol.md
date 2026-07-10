# 29. Host–Worker IPC Protocol

## 1. Transport

The .NET host starts one dedicated Python worker and communicates through stdin/stdout. Human-readable diagnostics are written only to stderr.

Frames use LSP-style byte framing:

```text
Content-Length: <UTF-8 byte count>\r\n
Content-Type: application/json; charset=utf-8\r\n
\r\n
<exact JSON bytes>
```

Limits:

- header section: 8 KiB;
- normal JSON frame: 8 MiB;
- one top-level JSON object per frame;
- duplicate headers, negative lengths, invalid UTF-8 and trailing partial frames are protocol errors;
- artifacts larger than the frame limit use an ACL-restricted file lease plus a small descriptor.

## 2. Envelope kinds

Only four wire-level kinds exist:

| Kind | Direction | Purpose |
|---|---|---|
| `request` | host → worker | bounded RPC request |
| `response` | worker → host | exactly one result or error |
| `event` | worker → host | ordered operation progress/evidence/terminal event |
| `cancel` | host → worker | idempotent operation cancellation |

Shutdown is the `worker.shutdown` request method, not a separate envelope kind. Raw secret values are never sent as a normal envelope; the host passes a short-lived secret/file-lease descriptor.

The canonical JSON Schema is `contracts/worker-envelope-v1.schema.json`. Pydantic and C# generated/handwritten models must pass the same contract vectors.

## 3. Request example

```json
{
  "protocol": "1.0",
  "kind": "request",
  "id": "req-01J00000000000000000000000",
  "method": "analysis.start",
  "operationId": "op-01J00000000000000000000000",
  "params": {}
}
```

Every request ID is unique for the worker lifetime. Long-running operations also have a stable operation ID used by events and cancellation.

## 4. Mandatory methods

- `worker.initialize`
- `worker.health`
- `worker.selfTest`
- `analysis.start`
- `browser.open`
- `browser.rescan`
- `browser.close`
- `download.start`
- `diagnostics.snapshot`
- `worker.shutdown`

Cancellation uses the `cancel` envelope. Method-specific cancellation aliases are not added unless compatibility requires them.

## 5. Initialization and capability negotiation

The host sends:

- supported protocol range;
- host build and locale;
- approved working/profile/temp roots;
- input/output/queue/time limits;
- feature policy flags;
- expected worker-directory and package-inventory hashes;
- external-tool lock descriptor IDs, never arbitrary paths.

The worker returns `WorkerHandshakeV1` containing worker/Python versions, package inventory hash, capabilities, reviewed plugin list and external-tool health.

A major protocol mismatch is fatal. Minor-version compatibility is feature-based: the host enables only capabilities whose required schema version is mutually supported.

## 6. Long-running operation sequence

1. Host sends a request with request ID and operation ID.
2. Worker validates policy and returns an immediate accepted response.
3. Worker emits monotonically increasing `sequence` events.
4. Progress events may be coalesced; protection, error and terminal events may not be dropped.
5. Exactly one terminal event is emitted: completed, failed or cancelled.
6. Events received after a terminal event are protocol violations.

The host records the highest accepted sequence and rejects duplicates or regressions.

## 7. Cancellation

Cancellation is idempotent. The worker acknowledges by emitting cancellation progress, cancels the registered task and its owned browser/tool children, and emits a terminal cancelled event. If it does not terminate within the configured grace period, the host closes stdin, terminates the Windows Job Object/process tree and starts a clean worker.

## 8. Secret and artifact leases

The host owns secret material. A worker request may contain only a descriptor with:

- opaque lease ID;
- declared purpose;
- operation ID;
- expiry;
- access mode;
- expected content type.

For tools that require cookie/header files, the host creates an ACL-restricted temporary file and revokes/deletes it after use. The worker never echoes lease contents, paths or signed URLs into responses, stderr or diagnostic packages.

## 9. Backpressure

Each operation has a bounded worker event queue. The policy is:

- coalesce byte/rate/ETA progress to at most 10 Hz;
- batch repetitive network evidence;
- stop accepting new evidence after configured candidate/byte limits;
- never drop terminal, protection or typed failure events;
- recycle the worker if the host stops consuming and the terminal-event reserve is exhausted.

## 10. Logging and fault handling

Protocol stdout is never logged raw. Local logs may contain method, request/operation IDs, frame size, duration, engine ID and redacted error code. Framing corruption, package-inventory mismatch, unexpected stdout text or repeated contract failures causes fail-closed worker recycle.

## v4.0 normative protocol corrections

`worker.initialize` uses one canonical `WorkerInitializeParams`: `supportedProtocolMin`, `supportedProtocolMax`, `hostVersion` and `locale`. The envelope `protocol` must equal the selected version. After successful initialization every request and cancel must use that exact version. Duplicate request IDs, reversed ranges, wrong-direction envelopes, operational calls before initialization and unknown fields are fatal typed protocol errors.

The protocol is strict within major version 1; forward compatibility is capability negotiation rather than silently ignoring unknown fields. There is one outbound writer queue/lock. Readers use exact-length loops and tolerate normal partial pipe reads. Method-specific DTOs enforce depth, collection and string limits.

Secrets use one mechanism only: ACL-restricted, purpose-bound, expiring file leases. There is no secret frame.
