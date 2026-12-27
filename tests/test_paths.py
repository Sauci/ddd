"""What ``ddd.paths`` says a file is: which of several files a path is, on the disk and not by its
spelling alone (:class:`~ddd.paths.Files`).

``resolve_path`` is held by the tests of the loader, which reads every file through it, and
``told_apart`` by those of the language server, whose filter names files with it.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ddd.paths import Files


def made(directory: Path, *names: str) -> list[Path]:
    """Files of these names, each holding its own."""
    paths = [directory / name for name in names]
    for path in paths:
        path.write_text(f"{path.name}\n", encoding="utf-8")
    return paths


class TestFiles:
    """One file is one file under each of its names.

    A disk that does not tell case apart, read through posix paths, gives one file as many
    resolved paths as its name has spellings. No system of the matrix has such a disk, so a hard
    link stands here for the second spelling, two names of one file.
    """

    def test_a_file_is_found_as_it_was_given(self, tree: Path) -> None:
        a, b = made(tree, "a.json", "b.json")
        assert Files([a, b]).find(b) == b

    def test_a_file_is_found_by_its_path_alone_where_it_is_gone(self, tree: Path) -> None:
        """What a path names is asked first, and a file taken away since was read all the same."""
        gone = tree / "gone.json"
        assert Files([gone]).find(gone) == gone

    def test_a_second_name_of_a_file_is_that_file(self, tree: Path) -> None:
        a, b = made(tree, "a.json", "b.json")
        os.link(b, tree / "second.json")
        assert Files([a, b]).find(tree / "second.json") == b

    def test_the_first_of_two_names_given_is_the_one_found(self, tree: Path) -> None:
        """In the order they were given, so that a message naming it is the same on every run."""
        (first,) = made(tree, "z.json")
        os.link(first, tree / "a.json")
        os.link(first, tree / "second.json")
        assert Files([first, tree / "a.json"]).find(tree / "second.json") == first

    def test_another_file_is_none_of_them(self, tree: Path) -> None:
        """Whatever it holds: a copy is a file of its own."""
        (a,) = made(tree, "a.json")
        copy = tree / "copy.json"
        copy.write_bytes(a.read_bytes())
        assert Files([a]).find(copy) is None

    @pytest.mark.parametrize("name", ["missing.json", "missing/a.json", "a\0b.json"])
    def test_a_path_that_cannot_be_looked_at_is_none_of_them(self, name: str, tree: Path) -> None:
        """One that is not there yet, as an output of a first run is, and one that no system
        looks at."""
        (a,) = made(tree, "a.json")
        assert Files([a]).find(tree / name) is None

    def test_one_that_cannot_be_looked_at_is_passed_over(self, tree: Path) -> None:
        """Among those given: they are told by their paths, and the others as before."""
        (a,) = made(tree, "a.json")
        os.link(a, tree / "second.json")
        files = Files([tree / "gone.json", tree / "a\0b.json", a])
        assert files.find(tree / "second.json") == a

    def test_none_holds_none(self, tree: Path) -> None:
        (a,) = made(tree, "a.json")
        assert Files().find(a) is None

    def test_two_files_of_one_number_on_two_disks_are_two(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Each disk numbers its own files, and starts low: two of them hold a file of number 7."""
        a, b = made(tree, "a.json", "b.json")
        real = Path.stat

        def numbered(path: Path, *, follow_symlinks: bool = True) -> os.stat_result:
            found = real(path, follow_symlinks=follow_symlinks)
            return os.stat_result((found.st_mode, 7, ord(path.name[0]), *found[3:]))

        monkeypatch.setattr(Path, "stat", numbered)
        assert Files([a]).find(b) is None

    @pytest.mark.usefixtures("no_file_numbers")
    def test_a_file_number_of_none_makes_no_two_files_one(self, tree: Path) -> None:
        """A file number of 0 is none at all, which a system reports where it has no number to
        give: files reading so are told by their paths, and no two of them are taken for one."""
        a, b, c = made(tree, "a.json", "b.json", "c.json")
        files = Files([a, b])
        assert files.find(b) == b
        assert files.find(c) is None

    def test_they_are_looked_at_once_and_not_before_a_path_is_there(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A run asks for every file it writes, and may have read thousands: a run into an empty
        directory looks at none of those it read, and any other at each of them once."""
        a, b, c, d = made(tree, "a.json", "b.json", "c.json", "d.json")
        looked: list[str] = []
        real = Path.stat

        def noted(path: Path, *, follow_symlinks: bool = True) -> os.stat_result:
            looked.append(path.name)
            return real(path, follow_symlinks=follow_symlinks)

        monkeypatch.setattr(Path, "stat", noted)
        files = Files([a, b])
        assert files.find(tree / "new.json") is None
        assert files.find(a) == a
        assert looked == ["new.json"]
        assert files.find(c) is None
        assert files.find(d) is None
        assert looked == ["new.json", "c.json", "a.json", "b.json", "d.json"]
