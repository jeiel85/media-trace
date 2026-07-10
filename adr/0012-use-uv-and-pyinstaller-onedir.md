# ADR 0012 — Use uv and PyInstaller onedir

Status: Accepted

Use uv for Python/runtime resolution and a committed lock. Package the worker with PyInstaller onedir. Do not depend on system Python and do not use onefile for release 1.0.
