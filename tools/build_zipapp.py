"""Build a reproducible standalone Python application without pip or setuptools."""

from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "takeboard"
OUTPUT = ROOT / "dist" / "takeboard.pyz"


def member(archive: ZipFile, name: str, data: bytes) -> None:
    info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    archive.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)


def build() -> None:
    OUTPUT.parent.mkdir(exist_ok=True)
    with ZipFile(OUTPUT, "w") as archive:
        member(archive, "__main__.py", b"from takeboard.cli import entry\nraise SystemExit(entry())\n")
        member(archive, "LICENSE", (ROOT / "LICENSE").read_bytes())
        for source in sorted(PACKAGE.iterdir(), key=lambda p: p.name):
            if source.is_file() and source.suffix in {".py", ".json", ".css"}:
                member(archive, f"takeboard/{source.name}", source.read_bytes())
    print(OUTPUT)


if __name__ == "__main__":
    build()
