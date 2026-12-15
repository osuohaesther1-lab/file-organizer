"""Tests for file_organizer.

Run with: python -m pytest
"""

import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import file_organizer  # noqa: E402
from file_organizer import (  # noqa: E402
    LOG_FILE_NAME,
    get_category,
    organize,
    undo,
    unique_destination,
)


# -- get_category --------------------------------------------------------
@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("photo.jpg", "Images"),
        ("clip.MP4", "Videos"),
        ("report.pdf", "Documents"),
        ("budget.xlsx", "Spreadsheets"),
        ("main.py", "Code"),
        ("setup.exe", "Installers"),
        ("font.woff2", "Fonts"),
        ("archive.tar", "Archives"),
        ("notes", "Other"),
        ("weird.unknown", "Other"),
    ],
)
def test_get_category(filename, expected):
    assert get_category(filename) == expected


# -- unique_destination --------------------------------------------------
def test_unique_destination_uses_plain_name_when_free(tmp_path):
    assert unique_destination(tmp_path, "a.txt") == tmp_path / "a.txt"


def test_unique_destination_numbers_collisions(tmp_path):
    (tmp_path / "a.txt").write_text("first")
    assert unique_destination(tmp_path, "a.txt") == tmp_path / "a (1).txt"

    (tmp_path / "a (1).txt").write_text("second")
    assert unique_destination(tmp_path, "a.txt") == tmp_path / "a (2).txt"


# -- organize ------------------------------------------------------------
def test_organize_moves_files_into_categories(tmp_path):
    (tmp_path / "notes.txt").write_text("hello")
    (tmp_path / "photo.jpg").write_text("image")
    (tmp_path / "script.py").write_text("print(1)")

    organize(tmp_path)

    assert (tmp_path / "Documents" / "notes.txt").read_text() == "hello"
    assert (tmp_path / "Images" / "photo.jpg").exists()
    assert (tmp_path / "Code" / "script.py").exists()
    assert (tmp_path / LOG_FILE_NAME).exists()


def test_organize_dry_run_moves_nothing(tmp_path):
    (tmp_path / "notes.txt").write_text("hello")

    organize(tmp_path, dry_run=True)

    assert (tmp_path / "notes.txt").exists()
    assert not (tmp_path / "Documents").exists()
    assert not (tmp_path / LOG_FILE_NAME).exists()


def test_organize_skips_hidden_files(tmp_path):
    (tmp_path / ".env").write_text("SECRET=1")
    (tmp_path / "notes.txt").write_text("hello")

    organize(tmp_path)

    assert (tmp_path / ".env").exists()
    assert (tmp_path / "Documents" / "notes.txt").exists()


def test_organize_keeps_the_log_when_a_file_cannot_be_moved(tmp_path, monkeypatch):
    (tmp_path / "a.txt").write_text("a")
    (tmp_path / "b.jpg").write_text("b")

    real_move = shutil.move

    def fake_move(source, destination):
        if Path(source).name == "b.jpg":
            raise OSError("locked by another process")
        return real_move(source, destination)

    monkeypatch.setattr(file_organizer.shutil, "move", fake_move)

    with pytest.raises(SystemExit) as exit_info:
        organize(tmp_path)
    assert exit_info.value.code == 1

    # The file that did move is still undoable.
    entries = json.loads((tmp_path / LOG_FILE_NAME).read_text(encoding="utf-8"))
    assert len(entries) == 1
    assert Path(entries[0]["to"]).exists()
    # The locked file is untouched.
    assert (tmp_path / "b.jpg").exists()


# -- undo ----------------------------------------------------------------
def test_undo_restores_files(tmp_path):
    (tmp_path / "notes.txt").write_text("hello")
    (tmp_path / "photo.jpg").write_text("image")

    organize(tmp_path)
    undo(tmp_path)

    assert (tmp_path / "notes.txt").read_text() == "hello"
    assert (tmp_path / "photo.jpg").read_text() == "image"
    assert not (tmp_path / LOG_FILE_NAME).exists()
    # Category folders that undo emptied are cleaned up.
    assert not (tmp_path / "Documents").exists()
    assert not (tmp_path / "Images").exists()


def test_undo_does_not_delete_unrelated_empty_folders(tmp_path):
    """Regression: undo used to remove every empty directory in the folder."""
    (tmp_path / "notes.txt").write_text("hello")
    (tmp_path / "MyEmptyFolder").mkdir()
    (tmp_path / "Projects" / "draft").mkdir(parents=True)

    organize(tmp_path)
    undo(tmp_path)

    assert (tmp_path / "notes.txt").exists()
    assert (tmp_path / "MyEmptyFolder").is_dir(), "undo deleted a user folder"
    assert (tmp_path / "Projects" / "draft").is_dir(), "undo deleted a user folder"


def test_undo_keeps_a_category_folder_that_still_holds_files(tmp_path):
    (tmp_path / "notes.txt").write_text("hello")
    (tmp_path / "Images").mkdir()
    (tmp_path / "Images" / "keep.jpg").write_text("keep")

    organize(tmp_path)
    undo(tmp_path)

    assert (tmp_path / "Images" / "keep.jpg").exists()


def test_undo_without_a_log_exits_with_an_error(tmp_path):
    with pytest.raises(SystemExit) as exit_info:
        undo(tmp_path)
    assert exit_info.value.code == 1


def test_undo_twice_fails_because_the_log_is_consumed(tmp_path):
    (tmp_path / "notes.txt").write_text("hello")

    organize(tmp_path)
    undo(tmp_path)

    with pytest.raises(SystemExit) as exit_info:
        undo(tmp_path)
    assert exit_info.value.code == 1
