# 24. Frozen Defaults — v4.0

- Source model: private repository; no public plugin ecosystem.
- Browser profile: ephemeral by default; saved profile is explicit opt-in.
- Chromium: sandbox on, downloads off, service workers blocked, no ambient environment.
- Network: approved public hosts only; private/loopback/link-local/reserved blocked outside local fixtures.
- HTTPX: `trust_env=False`, redirects handled manually.
- yt-dlp: built-ins only, `YTDLP_NO_PLUGINS=1` before import.
- Streamlink: built-in plugins only.
- Deno/EJS: absent.
- External Python plugins: absent.
- Secrets: DPAPI or ACL-restricted expiring file lease only.
- Worker output: host-created job directory only; host final move.
- FFmpeg/FFprobe: validated input plus plan-specific protocol whitelist.
- Python: 3.13.14; uv 0.10.0; committed frozen `uv.lock`; PyInstaller onedir.
- Scripts: PowerShell 7.4+.
- Final release gate: clean Windows 11 x64 VM.
