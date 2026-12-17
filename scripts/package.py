# SPDX-License-Identifier: GPL-2.0-or-later
"""Build and validate ``mailwoman.zip`` for the QGIS Plugins Repository."""

from __future__ import annotations

import argparse
import configparser
import pathlib
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLUGIN_DIR_NAME = "mailwoman"
PLUGIN = ROOT / PLUGIN_DIR_NAME
DEFAULT_OUT = ROOT / "dist" / f"{PLUGIN_DIR_NAME}.zip"

EXCLUDED_DIRS = frozenset({"__pycache__", ".git", ".pytest_cache", "tests", "dist"})
EXCLUDED_SUFFIXES = frozenset({".pyc", ".pyo", ".swp"})
REQUIRED_ARCHIVE_FILES = (
    f"{PLUGIN_DIR_NAME}/__init__.py",
    f"{PLUGIN_DIR_NAME}/metadata.txt",
    f"{PLUGIN_DIR_NAME}/icon.svg",
    f"{PLUGIN_DIR_NAME}/reverse_icon.svg",
    f"{PLUGIN_DIR_NAME}/LICENSE",
)
REQUIRED_METADATA_KEYS = (
    "name",
    "qgisMinimumVersion",
    "qgisMaximumVersion",
    "description",
    "version",
    "author",
    "email",
    "repository",
    "tracker",
    "homepage",
    "icon",
)
DEPRECATED_METADATA_KEYS = ("supportsQt6",)


def _should_exclude(path: pathlib.Path, plugin_root: pathlib.Path) -> bool:
    rel = path.relative_to(plugin_root)
    if any(part in EXCLUDED_DIRS or part.startswith(".") for part in rel.parts):
        return True
    if path.suffix in EXCLUDED_SUFFIXES:
        return True
    return False


def build_zip(output_path: pathlib.Path = DEFAULT_OUT) -> pathlib.Path:
    """Create a clean QGIS plugin zip archive at ``output_path``."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PLUGIN.rglob("*")):
            if path.is_dir() or _should_exclude(path, PLUGIN):
                continue
            archive.write(path, path.relative_to(ROOT).as_posix())
        for extra in ("LICENSE", "README.md"):
            extra_path = ROOT / extra
            if extra_path.is_file():
                archive.write(extra_path, f"{PLUGIN_DIR_NAME}/{extra}")
    return output_path


def validate_zip(archive_path: pathlib.Path) -> list[str]:
    """Validate that ``archive_path`` conforms to QGIS Plugins Repository rules."""
    errors: list[str] = []
    if not archive_path.is_file():
        return [f"Archive does not exist: {archive_path}"]

    with zipfile.ZipFile(archive_path, "r") as archive:
        names = archive.namelist()
        if not names:
            return ["Archive is empty"]

        for name in names:
            parts = pathlib.PurePosixPath(name).parts
            if not parts or parts[0] != PLUGIN_DIR_NAME:
                errors.append(f"Archive entry outside top-level {PLUGIN_DIR_NAME}/ directory: {name}")
            if any(part in EXCLUDED_DIRS for part in parts):
                errors.append(f"Excluded directory included in archive: {name}")
            if pathlib.PurePosixPath(name).suffix in EXCLUDED_SUFFIXES:
                errors.append(f"Excluded bytecode/temp file included in archive: {name}")

        for required in REQUIRED_ARCHIVE_FILES:
            if required not in names:
                errors.append(f"Missing required plugin file: {required}")

        meta_entry = f"{PLUGIN_DIR_NAME}/metadata.txt"
        if meta_entry in names:
            parser = configparser.ConfigParser()
            parser.read_string(archive.read(meta_entry).decode("utf-8"))
            if "general" not in parser:
                errors.append("metadata.txt missing [general] section")
            else:
                general = parser["general"]
                for key in REQUIRED_METADATA_KEYS:
                    if not general.get(key, "").strip():
                        errors.append(f"metadata.txt missing required key: {key}")
                for key in DEPRECATED_METADATA_KEYS:
                    if key in general:
                        errors.append(f"metadata.txt contains deprecated key: {key}")

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Package the Mailwoman QGIS plugin zip archive.")
    parser.add_argument("--output", "-o", type=pathlib.Path, default=DEFAULT_OUT, help="Output zip path")
    parser.add_argument("--check", action="store_true", help="Validate the generated zip archive")
    args = parser.parse_args(argv)

    out = build_zip(args.output)
    print(out)
    if args.check:
        errors = validate_zip(out)
        if errors:
            for err in errors:
                print(f"ERROR: {err}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
