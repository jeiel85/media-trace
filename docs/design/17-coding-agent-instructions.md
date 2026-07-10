# 17. Coding Agent Instructions

1. Implement exactly one backlog issue at a time.
2. Read the mapped requirement, acceptance test, contract and ADR before editing.
3. Do not redesign the WPF/Python split.
4. Prefer an approved open-source adapter over new protocol/extractor implementation.
5. Never expose third-party library objects in public contracts.
6. C# owns SQLite, DPAPI, queue state and final policy.
7. Python owns extraction/browser/manifest/download execution but not persistence.
8. Do not introduce arbitrary plugin loading, stealth, CAPTCHA solving, DRM or encryption handling.
9. Do not use `shell=True`, command strings, `eval`, `exec`, unsafe deserialization or unbounded reads.
10. Add offline tests and record exact commands/results in `IMPLEMENTATION_STATUS.md`.
11. Changing an IPC/schema/persisted contract requires versioning and compatibility tests.
12. A successful compile without mapped tests is not complete.


## Python implementation rule

Before implementing any analyzer or downloader, read `35-python-adapter-implementation-blueprint.md` and `36-runtime-compatibility-matrix.md`. Use the selected library API behind an adapter; do not replace it with ad-hoc scraping or CLI-output parsing without an ADR. Release dependencies must pass wheel-only frozen sync.
