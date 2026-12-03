"""Create a consistent PartyLab directory backup, or restore it to a new directory."""

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from . import storage

CORE = ("party.sqlite3",)
LEGACY_KEYS = ("editor.key", "admin.key")
UPLOAD = re.compile(r"[0-9a-f]{32}\.(?:png|jpg|webp|mp3|wav|ogg|mp4|webm)")


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def validate_data(folder):
    with closing(
        sqlite3.connect((folder / "party.sqlite3").as_uri() + "?mode=ro", uri=True)
    ) as db:
        if (
            db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
            or db.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError("Нарушена целостность SQLite")
        for (body,) in db.execute("SELECT body FROM editions"):
            for card in json.loads(body)["cards"]:
                for item in (card, *card.get("tiles", [])):
                    url = (item.get("media") or {}).get("url", "")
                    if url.startswith("/uploads/"):
                        name = url.removeprefix("/uploads/")
                        if (
                            not UPLOAD.fullmatch(name)
                            or not (folder / "uploads" / name).is_file()
                        ):
                            raise ValueError("Отсутствует вложение редакции игры")


def copy_file(source, target):
    if source.is_symlink() or not source.is_file():
        raise ValueError("Отсутствует обычный файл: " + source.name)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    target.chmod(0o600)


def transfer(source, destination, restore=False):
    source = Path(source).resolve(strict=True)
    destination = Path(destination).absolute()
    if (
        destination.exists()
        or destination.is_symlink()
        or destination.resolve().is_relative_to(source)
    ):
        raise ValueError("Выберите новый каталог назначения вне исходного каталога")
    with tempfile.TemporaryDirectory(
        prefix=".partylab-", dir=destination.parent
    ) as tmp:
        staged = Path(tmp) / "data"
        staged.mkdir(mode=0o700)
        if restore:
            manifest = json.loads((source / "manifest.json").read_text())
            if (
                not isinstance(manifest, dict)
                or manifest.get("format") not in (1, 2)
                or not isinstance(manifest.get("files"), dict)
                or not set(CORE) <= manifest["files"].keys()
            ):
                raise ValueError("Неполная резервная копия")
            for name, expected in manifest["files"].items():
                if (
                    name not in CORE
                    and not (manifest["format"] == 1 and name in LEGACY_KEYS)
                    and not (name.startswith("uploads/") and UPLOAD.fullmatch(name[8:]))
                ):
                    raise ValueError("Неизвестный файл в манифесте")
                if (source / name).resolve().parent not in (source, source / "uploads"):
                    raise ValueError("Файл находится вне копии")
                copy_file(source / name, staged / name)
                if checksum(staged / name) != expected:
                    raise ValueError("Контрольная сумма не совпала: " + name)
        else:
            db_uri = (source / CORE[0]).as_uri() + "?mode=ro"
            with (
                closing(sqlite3.connect(db_uri, uri=True)) as live,
                closing(sqlite3.connect(staged / CORE[0])) as snapshot,
            ):
                live.backup(snapshot)
            (staged / CORE[0]).chmod(0o600)
            files = list(CORE)
            uploads = source / "uploads"
            if uploads.is_dir():
                for path in sorted(uploads.iterdir()):
                    if UPLOAD.fullmatch(path.name):
                        name = "uploads/" + path.name
                        copy_file(path, staged / name)
                        files.append(name)
            manifest = dict(format=2, files={n: checksum(staged / n) for n in files})
            (staged / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        validate_data(staged)
        # Reserve the destination exclusively. The rename replaces our empty directory.
        destination.mkdir(mode=0o700)
        try:
            os.replace(staged, destination)
        except OSError:
            destination.rmdir()
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    create = subs.add_parser("create")
    create.add_argument("destination", type=Path)
    create.add_argument("--data", type=Path, default=storage.DATA)
    restore = subs.add_parser("restore")
    restore.add_argument("backup", type=Path)
    restore.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "create":
            transfer(args.data, args.destination)
        else:
            transfer(args.backup, args.destination, restore=True)
    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
        parser.exit(1, f"Ошибка: {exc}\n")
    print(f"Проверено: {args.destination}")


if __name__ == "__main__":
    main()
