from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

MAX_FRAME_BYTES = 8 * 1024 * 1024
MAX_STDERR_BYTES = 1024 * 1024


def encode_frame(value: dict[str, object]) -> bytes:
    payload = json.dumps(value, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii") + payload


def decode_frames(data: bytes) -> list[dict[str, Any]]:
    frames: list[dict[str, Any]] = []
    offset = 0
    while offset < len(data):
        header_end = data.find(b"\r\n\r\n", offset)
        if header_end < 0:
            raise RuntimeError("worker output ended with an incomplete frame header")
        header_lines = data[offset:header_end].decode("ascii").split("\r\n")
        headers: dict[str, str] = {}
        for line in header_lines:
            name, value = line.split(":", 1)
            normalized = name.strip().lower()
            if normalized in headers:
                raise RuntimeError(f"duplicate worker response header: {normalized}")
            headers[normalized] = value.strip()
        try:
            length = int(headers["content-length"])
        except (KeyError, ValueError) as exc:
            raise RuntimeError("worker response has no valid Content-Length") from exc
        if length < 0 or length > MAX_FRAME_BYTES:
            raise RuntimeError("worker response frame exceeds the smoke-test limit")
        payload_start = header_end + 4
        payload_end = payload_start + length
        if payload_end > len(data):
            raise RuntimeError("worker output ended with an incomplete frame payload")
        value = json.loads(data[payload_start:payload_end])
        if not isinstance(value, dict):
            raise RuntimeError("worker returned a non-object payload")
        frames.append(value)
        offset = payload_end
    return frames


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("worker", type=Path)
    args = parser.parse_args()
    worker = args.worker.resolve()
    if not worker.is_file():
        raise FileNotFoundError(worker)

    request_bytes = b"".join(
        (
            encode_frame(
                {
                    "protocol": "1.0",
                    "kind": "request",
                    "id": "smoke-init",
                    "method": "worker.initialize",
                    "params": {
                        "supportedProtocolMin": "1.0",
                        "supportedProtocolMax": "1.0",
                        "hostVersion": "0.1.0-smoke",
                        "locale": "ko-KR",
                    },
                }
            ),
            encode_frame(
                {
                    "protocol": "1.0",
                    "kind": "request",
                    "id": "smoke-stop",
                    "method": "worker.shutdown",
                    "params": {},
                }
            ),
        )
    )
    completed = subprocess.run(  # noqa: S603 - absolute reviewed release artifact
        [str(worker)],
        input=request_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=worker.parent,
        timeout=15,
        check=False,
    )
    if len(completed.stderr) > MAX_STDERR_BYTES:
        raise RuntimeError("packaged worker emitted excessive stderr")
    if completed.returncode != 0:
        diagnostic = completed.stderr[-4096:].decode("utf-8", errors="replace")
        raise RuntimeError(f"packaged worker exited with {completed.returncode}: {diagnostic}")

    frames = decode_frames(completed.stdout)
    by_id = {frame.get("id"): frame for frame in frames}
    for request_id in ("smoke-init", "smoke-stop"):
        response = by_id.get(request_id)
        if response is None or response.get("kind") != "response" or "result" not in response:
            raise RuntimeError(f"missing successful response for {request_id}: {frames}")

    initialize_result = by_id["smoke-init"].get("result")
    if not isinstance(initialize_result, dict):
        raise RuntimeError("initialize result is not an object")
    if initialize_result.get("selectedProtocol") != "1.0":
        raise RuntimeError(f"unexpected negotiated protocol: {initialize_result}")
    package_hash = initialize_result.get("packageMetadataSha256")
    if not isinstance(package_hash, str) or len(package_hash) != 64:
        raise RuntimeError(f"missing package metadata digest: {initialize_result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
