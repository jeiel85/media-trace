# 09. Storage, Security, and Privacy

## 1. Directory layout

```text
%LOCALAPPDATA%\MediaTrace\
├─ Data\mediatrace.db
├─ Profiles\<profile-id>\
├─ Runtime\Tools\<tool>\<version>\
├─ Runtime\Browsers\<playwright-revision>\
├─ Logs\
├─ Diagnostics\
├─ Temp\<job-id>\
├─ Rules\
└─ Config\
```

Downloaded media goes only to a user-selected directory.

## 2. Data classes

| Class | Examples | At-rest rule | Logging rule |
|---|---|---|---|
| Public | app version, codec name, redacted host/path | plaintext allowed | allowed |
| Personal local | output path, profile name, page title/history | local DB | redacted when exported |
| Sensitive | signed URL, Authorization/header value, applicable cookies | DPAPI `CurrentUser` or profile only | prohibited |
| Secret transient | decrypted request-context material, cookie temp file | memory/ACL temp lease only | prohibited |

Raw signed media URLs and request headers are never embedded in ordinary result JSON, plan JSON, error JSON, or logs. Persisted contracts use redacted values plus `SecretReferenceId`.

## 3. SQLite rules

- WAL mode, foreign keys, busy timeout, and explicit transactions are mandatory.
- Forward-only numbered migrations run after a database backup.
- A failed migration restores the backup and starts in read-only recovery mode.
- Corrupt row payloads are quarantined individually when possible; one invalid job cannot prevent shell startup.
- Repository APIs use parameters only; no user-derived SQL fragments.

## 4. DPAPI envelope

Use `ProtectedData.Protect(..., DataProtectionScope.CurrentUser)` with per-install random optional entropy stored under a current-user ACL. Each secret envelope stores:

- envelope version;
- purpose;
- creation and expiry UTC;
- protected bytes;
- plaintext SHA-256 kept only in memory during verification;
- maximum allowed plaintext size.

Machine scope is prohibited. DPAPI prevents another Windows user from directly decrypting the record; it does not protect against malware already running as the same user.

## 5. Secret lease model

```csharp
public interface ISecretStore
{
    Task<SecretReferenceId> StoreAsync(
        SecretPurpose purpose,
        ReadOnlyMemory<byte> plaintext,
        DateTimeOffset? expiresAtUtc,
        CancellationToken cancellationToken);

    Task<IAsyncDisposableSecretLease<ReadOnlyMemory<byte>>> AcquireAsync(
        SecretReferenceId id,
        CancellationToken cancellationToken);

    Task DeleteAsync(SecretReferenceId id, CancellationToken cancellationToken);
}
```

Leases are short-lived, non-cacheable, never returned to ViewModels, and zero memory where practical. Expired secrets cannot be acquired.

## 6. Central redaction

Mandatory sensitive names, case-insensitive:

```text
authorization, proxy-authorization, cookie, set-cookie,
token, access_token, refresh_token, id_token,
sig, signature, policy, key, api_key, apikey,
expires, key-pair-id, x-amz-signature, x-amz-credential,
x-goog-signature, x-goog-credential
```

URI redaction retains scheme, host, normalized port, path, and query-key names while replacing values. Unknown query values are redacted in exported diagnostics by default. Exception messages, process output, JSON payload excerpts, and command snapshots all pass through the same service before persistence.

## 7. Browser profile rules

- Profiles are created and used only by MediaTrace.
- No cookie/password import from other browsers.
- Cookies remain in the profile unless a candidate-specific execution lease is created.
- Deleting a profile requires browser shutdown and explicit confirmation.
- Backup/export/sync is not supported in release 1.0.
- A profile is sensitive local state and is never placed in diagnostics.

## 8. Network policy

- TLS validation remains enabled; ignore-certificate-errors is prohibited in release builds.
- Unsupported schemes are blocked.
- Static fetch/internal downloader validate every redirect and resolved address.
- Private/loopback/link-local targets require developer fixture mode.
- Browser and child-process filtering are defense-in-depth rather than an OS sandbox; residual risk is documented in `22-threat-model.md`.
- Custom proxy credentials are deferred.

## 9. File-system policy

- Canonicalize before create/write/move/delete.
- Reject traversal, alternate data streams, reserved Windows devices, and unsafe final components.
- Never derive a directory from page metadata.
- Refuse destructive cleanup through reparse points or outside the job root.
- Secret temp files use current-user-only ACLs and exclusive handles.
- Diagnostic export cannot target browser profile, runtime tool, or active temp directories.

## 10. Tool execution policy

- Executable comes from `IToolchainManager`; arbitrary paths never reach `IProcessRunner`.
- Bundled tools require SHA-256 match.
- Shell execution and free-form argument strings are prohibited.
- Arguments use `ProcessStartInfo.ArgumentList`.
- Environment variables are allowlisted.
- stdout/stderr have byte, line, and time limits.
- cancellation and timeout terminate the full process tree.
- tools run unelevated as the current user.

## 11. Retention defaults

| Data | Default |
|---|---:|
| completed history | unlimited, user-configurable |
| failed safe metadata | 30 days |
| redacted logs | 14 days and 200 MiB cap |
| failed media temp | 7 days |
| diagnostics | 7 days |
| encrypted signed URL/request context | completion, or 7 days after failure |

Retention cleanup is idempotent and never follows reparse points. “Delete now” does not claim forensic erasure.

## 12. Release security evidence

- canary scan of logs, DB export, diagnostics, process snapshots, and temp metadata;
- DPAPI same-user success/different-user failure test where CI environment supports it;
- path traversal/reparse point tests;
- command-injection tests with hostile titles, URLs, headers, and rule values;
- tool hash mismatch rejection;
- private-network policy tests;
- no-telemetry network capture during offline fixture suite;
- signed release SBOM and third-party notices.

## v4.0 private-v1 security baseline

Private source control reduces public disclosure obligations but does not make web inputs trustworthy. The app therefore uses: recursive key-based redaction; full URL query-value removal; userinfo/fragment removal; opaque-path masking; diagnostic allowlists and a final secret-canary scan; ephemeral browser profiles by default; central SSRF policy; no ambient proxy/certificate/plugin environment; no external plugin discovery; locked wheels and binaries; and Job Object process-tree termination.

The worker runs as the same Windows user and is not claimed to be unable to read the database. This residual risk is documented. The design minimizes exposure rather than claiming a sandbox.
