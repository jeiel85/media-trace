# 08. Private-v1 Site Adapter and Declarative Rule Model

## 1. Extension levels

### Declarative site rule

A bounded JSON document containing host patterns, CSS selectors, JMESPath expressions, header-name hints and browser interaction hints. It cannot execute code, create arbitrary requests or supply command-line arguments.

### First-party adapter

Reviewed Python code stored in the private repository and compiled into the locked worker. Adapters are registered explicitly in source through `AdapterRegistry`; there is no entry-point discovery, plugin folder scanning, `PYTHONPATH` loading or user wheel installation.

## 2. Adapter contract

Adapters receive immutable bounded views and return normalized evidence. They cannot access host SQLite/DPAPI services, alter protected-media policy, select arbitrary executables or write outside the leased job directory.

## 3. Failure isolation

Adapter deadlines and result limits are enforced by the pipeline. An adapter exception becomes recoverable evidence and generic analyzers continue. The worker remains a same-user process, not a hostile-code sandbox; only reviewed first-party adapters are allowed.

## 4. Future plugin decision

A public or third-party plugin SDK is explicitly deferred. It requires a new ADR, separate-process isolation and license/security review before implementation.
