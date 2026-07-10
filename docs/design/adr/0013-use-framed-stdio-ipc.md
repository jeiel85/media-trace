# ADR 0013 — Use framed stdio IPC

Status: Accepted

Use a private child-process channel with Content-Length framed JSON. Do not open a localhost port. The host supervises process lifetime and validates all messages against versioned contracts.
