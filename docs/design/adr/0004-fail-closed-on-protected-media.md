# ADR 0004: Fail closed on protected or encrypted media

**Status:** Accepted

## Decision

Any EME signal, encrypted media event, HLS key declaration other than NONE, DASH ContentProtection, or equivalent adapter evidence blocks download planning.

## Consequences

Some technically decryptable non-DRM encrypted streams will also be blocked. This is intentional. MediaTrace never fetches keys or performs license workflows.
