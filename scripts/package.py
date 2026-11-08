# SPDX-License-Identifier: GPL-2.0-or-later
"""Build mailwoman_qgis.zip, the file QGIS installs with 'Install from ZIP'."""

import pathlib
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "mailwoman_qgis"
OUT = ROOT / "dist" / "mailwoman_qgis.zip"


def main() -> None:
    OUT.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(PLUGIN.rglob("*")):
            if path.is_dir() or "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            archive.write(path, path.relative_to(ROOT))
        for extra in ("LICENSE", "README.md"):
            archive.write(ROOT / extra, f"mailwoman_qgis/{extra}")
    print(OUT)


if __name__ == "__main__":
    main()
