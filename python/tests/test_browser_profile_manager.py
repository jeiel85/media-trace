from __future__ import annotations

from pathlib import Path

import pytest

from mediatrace_worker.browser.profile_manager import InvalidProfileId, ProfileManager


def _manager(tmp_path: Path) -> ProfileManager:
    return ProfileManager(profiles_root=tmp_path / "profiles")


class TestResolveNamedProfile:
    def test_creates_and_returns_confined_directory(self, tmp_path: Path) -> None:
        manager = _manager(tmp_path)
        resolved = manager.resolve_named_profile("my-profile")
        assert resolved.is_dir()
        assert resolved.parent == (tmp_path / "profiles").resolve()

    def test_idempotent_for_existing_profile(self, tmp_path: Path) -> None:
        manager = _manager(tmp_path)
        first = manager.resolve_named_profile("repeat")
        second = manager.resolve_named_profile("repeat")
        assert first == second

    @pytest.mark.parametrize(
        "profile_id",
        [
            "",
            "..",
            "../escape",
            "a/b",
            "a\\b",
            "a.b",
            ".hidden",
            "a" * 65,
            "with space",
            "with!bang",
        ],
    )
    def test_rejects_invalid_profile_ids(self, tmp_path: Path, profile_id: str) -> None:
        manager = _manager(tmp_path)
        with pytest.raises(InvalidProfileId):
            manager.resolve_named_profile(profile_id)

    def test_rejected_profile_id_never_touches_filesystem(self, tmp_path: Path) -> None:
        manager = _manager(tmp_path)
        with pytest.raises(InvalidProfileId):
            manager.resolve_named_profile("../escape")
        assert not (tmp_path / "escape").exists()


class TestListNamedProfiles:
    def test_empty_when_root_does_not_exist(self, tmp_path: Path) -> None:
        manager = _manager(tmp_path)
        assert manager.list_named_profiles() == []

    def test_lists_created_profiles_sorted(self, tmp_path: Path) -> None:
        manager = _manager(tmp_path)
        manager.resolve_named_profile("zebra")
        manager.resolve_named_profile("apple")
        assert manager.list_named_profiles() == ["apple", "zebra"]

    def test_ignores_non_directory_entries(self, tmp_path: Path) -> None:
        manager = _manager(tmp_path)
        manager.resolve_named_profile("real-profile")
        (tmp_path / "profiles" / "stray-file.txt").write_text("x")
        assert manager.list_named_profiles() == ["real-profile"]


class TestRemoveNamedProfile:
    def test_removes_existing_profile_directory(self, tmp_path: Path) -> None:
        manager = _manager(tmp_path)
        path = manager.resolve_named_profile("to-remove")
        (path / "cookie-jar.sqlite").write_text("data")
        manager.remove_named_profile("to-remove")
        assert not path.exists()

    def test_removing_nonexistent_profile_does_not_raise(self, tmp_path: Path) -> None:
        manager = _manager(tmp_path)
        manager.remove_named_profile("never-existed")

    def test_rejects_invalid_profile_id(self, tmp_path: Path) -> None:
        manager = _manager(tmp_path)
        with pytest.raises(InvalidProfileId):
            manager.remove_named_profile("../escape")
