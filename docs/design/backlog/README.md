# Machine-readable Backlog

`implementation-backlog.csv` is the issue import/source-of-truth companion to `15-implementation-backlog.md`.

- `depends_on` is the minimum sequential dependency, not every architectural dependency.
- Expand requirement/test ranges when importing into a tracker if the tracker cannot interpret ranges.
- One issue should remain small enough for one focused coding-agent session.
- Never close an issue without the listed primary output, mapped tests, and `IMPLEMENTATION_STATUS.md` evidence.
