from __future__ import annotations

import json
import sys
import time
from typing import Any


def write_stderr(event: str, **fields: Any) -> None:
    entry: dict[str, Any] = {"ts": time.time(), "event": event, **fields}
    line = json.dumps(entry, ensure_ascii=False, separators=(",", ":"), default=str) + "\n"
    sys.stderr.write(line)
    sys.stderr.flush()
