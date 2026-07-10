# ADR 0011 — Embed yt-dlp and Streamlink as Python libraries

Status: Accepted

Use their documented Python APIs behind MediaTrace adapters rather than parsing CLI JSON as the primary integration. FFmpeg remains an external process. CLI fallback is allowed only as a diagnosed compatibility path and must use the same typed option builder.
