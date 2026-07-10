# ADR 0014: Private v1 has no external code plugins

## Status

Accepted.

## Decision

Private v1 loads no third-party Python entry points, arbitrary wheels, local plugin directories or Deno scripts. Site-specific behavior is implemented as reviewed first-party adapters or declarative rules committed to the private repository.

## Consequences

The attack surface and packaging variability are reduced. Adding a site may require a normal application release. A future plugin system requires a new ADR, signature/trust design and sandbox analysis.
