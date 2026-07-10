# Private v1 security baseline

## 1. Trust model

MediaTrace application code remains private. That reduces public extension and disclosure obligations, but it does not make downloaded pages, manifests, browser sessions, media files, Python packages, browser binaries or FFmpeg inputs trustworthy.

The .NET host is the policy authority. The Python worker is a supervised capability process and **not** an operating-system security sandbox. It runs under the same Windows user and must be treated as able to access that user's files unless a future release adds a separately verified sandbox.

## 2. Mandatory defaults

| Area | Private v1 default |
|---|---|
| Browser profile | Ephemeral per job; persistent profile only after explicit user selection |
| Browser downloads | Disabled |
| Chromium sandbox | Enabled; `--no-sandbox` forbidden |
| Service workers | Blocked unless an approved site rule explicitly enables them |
| TLS | Certificate errors are not ignored |
| Environment | Minimal allowlist; proxy, certificate and Python path variables are not inherited |
| yt-dlp | External plugin discovery disabled before import |
| Python plugins | No external wheel or entry-point discovery |
| Deno/EJS | Not packaged in Private v1 |
| Secrets | Purpose-bound ACL file leases; raw secrets never enter ordinary DTOs or logs |
| Network | Approved public hosts only by default; every redirect and derived URL revalidated |
| FFmpeg/FFprobe | Rewritten local manifests and plan-specific protocol allowlists |
| Worker output | Job staging directory only; host validates and moves the final file |
| Diagnostics | Recursive redaction, query-value removal, opaque path masking and final canary scan |
| Dependency install | Locked, frozen and hash/inventory recorded; no runtime `pip install` |

## 3. Network target policy

The same target policy must be applied before every network-capable engine operation:

1. Accept only `http` and `https` for remote media resources.
2. Normalize host names and reject userinfo, malformed ports and ambiguous numeric address forms.
3. Resolve all A and AAAA records.
4. Reject loopback, unspecified, link-local, multicast, documentation, reserved and private addresses.
5. Validate every redirect before following it.
6. Re-resolve before material use to reduce DNS rebinding exposure.
7. Validate HLS playlists, segment/key/subtitle URIs, DASH `BaseURL` and segment templates, thumbnails and captions.
8. Block private-network access outside an explicit developer-only fixture mode.

A browser cannot be fully mediated by the Python HTTP client. Private v1 therefore combines approved-host navigation policy, request interception where supported and a conservative site allowlist. Unknown hosts are blocked rather than silently allowed.

## 4. Media-tool boundary

Remote manifests are parsed and normalized in Python. MediaTrace writes a local, validated manifest in the job directory. FFmpeg and FFprobe receive only host-generated arguments and a minimum protocol allowlist. The following protocols are forbidden unless a future ADR explicitly changes the policy:

`concat`, `concatf`, `subfile`, `pipe`, `data`, `smb`, `ssh`, `ftp` and every protocol not required by the concrete plan.

`file` may be allowed only for files proven to reside under the canonical job directory. Arguments are passed as an argument vector; no shell command string is constructed.

## 5. Protected media

The application fails closed when it observes EME use, an encrypted media event, DASH `ContentProtection`, protected HLS session keys, or an active HLS key method other than `NONE`. `EXT-X-KEY:METHOD=NONE` clears active HLS encryption state and is not itself a protection signal. MediaTrace does not fetch encryption keys or implement DRM, authentication, CAPTCHA or anti-bot bypass.

## 6. Secret handling

The .NET host owns DPAPI protection and secret persistence. A worker operation receives only a descriptor for a short-lived ACL-restricted lease file. A lease contains the minimum headers/cookies required for one operation, expires quickly, is never copied to diagnostics, and is deleted by both worker and host cleanup paths.

Redaction is defense in depth, not permission to log raw data. Subprocess stdout/stderr is bounded and filtered before persistence. URLs in diagnostics omit userinfo, fragments and all query values; suspicious path components are replaced or hashed.

## 7. Private repository controls

- Keep the repository private and require multi-factor authentication for the hosting account.
- Do not commit cookies, HAR files, browser profiles, downloaded media, `.env`, tool binaries or signing material.
- Enable secret scanning and dependency alerts when the private hosting plan supports them.
- Store release binaries separately from source and record their SHA-256 values.
- Review the license and build configuration of every redistributed FFmpeg build before sharing binaries with anyone else.
- Reassess third-party notices and redistribution obligations before any public or third-party distribution.

## 8. Required evidence before real-site testing

Real authenticated sites may be tested only after the evidence for `AT-057` through `AT-070` is recorded. In particular, redaction canaries, network-target rejection, FFmpeg protocol rejection, yt-dlp plugin disablement, frozen dependency sync, Job Object cleanup and host-only final-file movement must pass.
