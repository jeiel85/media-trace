from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

# Alphanumeric plus underscore/hyphen only, 1-64 chars: no "/", "\\" or "." can ever
# appear, so a validated profile_id cannot represent a path-traversal sequence and a
# resolved (profiles_root / profile_id) path can never escape profiles_root.
_PROFILE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


class InvalidProfileId(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ProfileManager:
    """Resolves named/persistent Chromium profile directories.

    Browser sessions are ephemeral by default (FR-100/FR-047): a caller that never
    asks for a named profile gets ``profile_path=None``, and ``BrowserManager``
    launches a plain non-persistent context that Playwright itself tears down when the
    browser closes - no on-disk profile directory is ever created for that path, so
    there is nothing for this manager to create or clean up in the ephemeral case.
    A named/persistent profile is opt-in and confined to ``profiles_root``.
    """

    profiles_root: Path

    def resolve_named_profile(self, profile_id: str) -> Path:
        if not _PROFILE_ID_RE.fullmatch(profile_id):
            raise InvalidProfileId(f"invalid profile id: {profile_id!r}")
        path = self.profiles_root / profile_id
        path.mkdir(parents=True, exist_ok=True)
        return path.resolve()

    def list_named_profiles(self) -> list[str]:
        if not self.profiles_root.exists():
            return []
        return sorted(entry.name for entry in self.profiles_root.iterdir() if entry.is_dir())

    def remove_named_profile(self, profile_id: str) -> None:
        if not _PROFILE_ID_RE.fullmatch(profile_id):
            raise InvalidProfileId(f"invalid profile id: {profile_id!r}")
        shutil.rmtree(self.profiles_root / profile_id, ignore_errors=True)
