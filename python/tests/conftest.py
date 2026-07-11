from __future__ import annotations

from hypothesis import settings

# docs/design/34-python-quality-gates.md's "Property tests" section requires that
# "every discovered counterexample becomes a fixed regression fixture" - that only
# works if Hypothesis's on-disk example database (its default
# DirectoryBasedExampleDatabase, rooted at python/.hypothesis/) stays enabled, so it
# is deliberately left untouched here (no ``database=`` override). ``deadline=None``
# only relaxes the per-example wall-clock health check, which would otherwise produce
# flaky failures on a loaded CI/dev machine unrelated to correctness.
settings.register_profile("default", deadline=None, print_blob=True)
settings.load_profile("default")
