from __future__ import annotations

import sys

from mediatrace_worker.protocol.diagnostics import write_stderr
from mediatrace_worker.protocol.framing import FrameReader, FrameWriter
from mediatrace_worker.protocol.server import ProtocolServer


async def run_worker() -> None:
    write_stderr("worker.starting")
    reader = FrameReader(sys.stdin.buffer)
    writer = FrameWriter(sys.stdout.buffer)
    server = ProtocolServer(reader=reader, writer=writer)
    write_stderr("worker.ready")
    await server.run()
