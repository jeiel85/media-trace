# 33. Build-vs-Reuse Decision Matrix

| Capability | Reuse | Custom MediaTrace code |
|---|---|---|
| site extraction | yt-dlp + Streamlink | adapters, policy, normalization |
| browser control | Playwright | profile policy, evidence mapper, EME hook |
| HTTP | HTTPX | bounds, secret context, retries, redaction |
| HTML | selectolax | target selectors and evidence mapping |
| HLS | m3u8 | protection policy and normalized model |
| DASH | lxml/defusedxml | supported subset mapper and protection policy |
| JSON query | JMESPath | declarative rule schema and limits |
| site adaptation | explicit first-party registry + declarative rules | no runtime discovery |
| validation models | Pydantic | canonical MediaTrace schemas |
| candidate similarity | RapidFuzz | deterministic fingerprint and thresholds |
| retries | tenacity | error classification and retry eligibility |
| media transfer/mux | yt-dlp/Streamlink/FFmpeg | immutable plan and engine selector |
| media inspection | FFprobe | acceptance policy and result mapper |
| packaging | uv + PyInstaller | release manifest and host integration |
| tests | pytest/Hypothesis/respx | fixtures and product acceptance cases |
| SBOM/audit | CycloneDX/pip-audit/pip-licenses | release aggregation and waivers |

Custom code must focus on product policy, contracts, safety, orchestration and UX—not reimplementing protocol ecosystems.

## v4.0 private-v1 decisions

- Reuse yt-dlp and Streamlink built-ins; disable external plugin discovery.
- Reuse Playwright with secure defaults; do not reuse the user's normal browser profile.
- Reuse FFmpeg/FFprobe only behind validated manifests and protocol allowlists.
- Build a small central `NetworkTargetPolicy`, redaction layer, lease protocol and host final-move boundary because no reused tool can enforce them consistently across every engine.
- Defer Deno, external plugin SDK, automatic updates and public release infrastructure.
