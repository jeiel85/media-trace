# 18. Risk Register

| Risk | Impact | Control |
|---|---|---|
| website/extractor churn | analysis failure | yt-dlp + Streamlink + generic/browser fallback; maintenance locks |
| Python dependency conflict | worker unavailable | uv lock, Python patch pin, packaged smoke tests |
| binary wheel/PyInstaller regression | release failure | Python 3.13 baseline, onedir, clean-VM matrix |
| worker protocol drift | feature failure | canonical schemas, major/minor handshake, contract tests |
| worker crash/hang | interrupted jobs | process supervision, deadlines, recycle |
| browser profile/session exposure | account risk | dedicated profile, ACL, explicit deletion, no import |
| secret in third-party exception | privacy leak | adapter mapping and central redaction canaries |
| plugin supply-chain compromise | code execution | locked allowlist, wheel hashes, no UI install |
| FFmpeg license/build ambiguity | distribution risk | exact build gate and notices |
| false DRM negative | policy breach | multiple independent signals and host fail-closed decision |
| false DRM positive | unavailable download | evidence UI and no bypass; future reviewed policy refinement |
| OSS project abandonment | maintainability | replaceable adapters and component owner field |
| overusing libraries | complexity/bloat | build-vs-reuse review and dependency budget |

| R-20 | Secret leakage through URL/tool stderr | Critical | Recursive redaction, diagnostic allowlist and canary scan | Host security owner |
| R-21 | SSRF into localhost/LAN/cloud metadata | Critical | Central per-engine DNS/redirect/nested URL policy | Network policy owner |
| R-22 | FFmpeg protocol confusion/local file read | Critical | Parse/rewrite manifest and plan-specific protocol whitelist | Download owner |
| R-23 | Ambient yt-dlp plugin execution | Critical | `YTDLP_NO_PLUGINS=1` before import and self-test | Worker owner |
| R-24 | Same-user worker reads local files | High residual | No sandbox claim, minimize leases/profile/output access; future AppContainer review | Architecture owner |
| R-25 | Dependency substitution | High | uv/tool hashes, frozen lock, wheel-only sync, no auto-update | Supply-chain owner |
