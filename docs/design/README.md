# MediaTrace Design Bundle v4.0 — Private v1 Hardened Final

Implementation-ready design for a private Windows 11 WPF/.NET 10 host with a supervised Python 3.13 media worker. It targets non-DRM media the operator is authorized to access. DRM, authentication, CAPTCHA and anti-bot circumvention are explicitly excluded.

This revision closes the prior contract, TFM, IPC, HLS and security findings; removes external plugins and Deno from private v1; adds central network/FFmpeg/browser/redaction controls; includes `uv.lock`; and requires a final Windows clean-VM gate before release approval. Start with `README.ko.md` and `23-implementation-start-guide.md`.

## Final assurance documents

- `38-private-v1-security-baseline.md`
- `39-final-correction-matrix.md`
- `40-final-validation-report.md`
