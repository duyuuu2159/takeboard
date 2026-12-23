"""Takeboard command-line entry point."""

from __future__ import annotations

import argparse
from importlib.resources import files
import os
from pathlib import Path
import sys
import tempfile

from . import __version__
from .html import html_report
from .model import SpecError
from .parse import MAX_BYTES, clock, duration, load_show
from .plan import plan
from .report import conflict, csv_report, json_report, text_report


_RENDER = {"text": text_report, "csv": csv_report, "json": json_report, "html": html_report}
_SUFFIX = {".txt": "text", ".csv": "csv", ".json": "json", ".html": "html", ".htm": "html"}


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="takeboard",
        description="Time a run of show, protect hard clocks, and replan after overruns.",
        epilog="Exit: 0 on time · 1 missed anchor (report still written) · 2 invalid input or I/O.",
        allow_abbrev=False,
    )
    p.add_argument("--version", action="version", version=f"Takeboard {__version__}")
    p.add_argument("--help-zh", action="store_true", help="print Chinese help and exit")
    p.add_argument("--lang", choices=("zh", "zh-CN", "bilingual"), default="bilingual",
                   help="text labels and warnings: Chinese or bilingual")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("input", nargs="?", type=Path, help="UTF-8 .csv or .json show")
    source.add_argument("--demo", action="store_true", help="plan the bundled Night Ferry show")
    source.add_argument("--sample", action="store_true", help="emit editable demo JSON, not a report")
    p.add_argument("--title", help="show title")
    p.add_argument("--start", metavar="HH:MM[:SS]", help="opening clock (required for CSV)")
    p.add_argument("--end", metavar="HH:MM[:SS]", help="hard finish including the last gap")
    live = p.add_mutually_exclusive_group()
    live.add_argument("--actual", action="append", metavar="ID=MM:SS",
                      help="observed length; repeat for each completed cue; 0 skips the cue")
    live.add_argument("--through", metavar="ID=HH:MM[:SS]",
                      help="observed stop before the gap; earlier cues kept at original plan")
    p.add_argument("-f", "--format", choices=_RENDER, help="default: infer from output or text")
    p.add_argument("-o", "--output", type=Path, help="write UTF-8 to file instead of stdout")
    p.add_argument("--force", action="store_true", help="replace an existing report, never the input")
    return p


def _help_zh() -> str:
    return """用法：takeboard [选项] (--demo | --sample | 输入文件)

为节目流程安排时长、保护硬性时点，并在现场超时后重新规划。
输入文件：UTF-8 编码的 .csv 或 .json 节目单。

选项：
  -h, --help              显示英文帮助并退出
  --help-zh               显示本中文帮助并退出
  --lang zh               用中文显示文本报告及冲突提示，保留原始节目内容
  --version               显示版本号并退出
  --demo                  规划内置的《夜航电台》示例
  --sample                导出可编辑的示例 JSON，不生成报告
  --title 标题            指定节目标题
  --start HH:MM[:SS]      开始时刻（CSV 必填）
  --end HH:MM[:SS]        硬性结束时刻（包括最后一段间隔）
  --actual ID=MM:SS       填入已完成环节的实际时长；可重复指定，0 表示跳过
  --through ID=HH:MM[:SS] 填入当前环节结束时刻（不含之后间隔）
  -f, --format 格式       text、csv、json 或 html
  -o, --output 路径       写入 UTF-8 文件；默认写到标准输出
  --force                 替换已有报告；永不覆盖输入文件

退出码：0 按时完成；1 错过硬性时点（报告仍会写出）；2 输入或 I/O 错误。
"""


def _pair(token: str, where: str) -> tuple[str, str]:
    name, sep, value = token.partition("=")
    if not sep or not name or not value:
        raise SpecError(f"{where}: expected ID=value")
    return name, value


def _render(args: argparse.Namespace) -> tuple[str, list[str]]:
    if args.sample:
        if any(v is not None for v in (args.start, args.end, args.title, args.actual, args.through,
                                       args.format)):
            raise SpecError("--sample only accepts --output and --force")
        return files("takeboard").joinpath("demo.json").read_text(encoding="utf-8"), []
    if args.demo:
        raw = files("takeboard").joinpath("demo.json").read_bytes()
        source_format = "json"
    else:
        source_format = args.input.suffix[1:].lower()
        if source_format not in ("json", "csv"):
            raise SpecError("input must be a .csv or .json file")
        with args.input.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    show = load_show(raw, source_format, start=args.start, end=args.end, title=args.title)
    actual = {}
    for token in args.actual or []:
        name, value = _pair(token, "--actual")
        if name in actual:
            raise SpecError(f"--actual: duplicate cue {name!r}")
        actual[name] = duration(value, "--actual")
    through = None
    if args.through is not None:
        name, value = _pair(args.through, "--through")
        through = (name, clock(value, "--through"))
    result = plan(show, actual=actual, through=through)
    fmt = args.format or (_SUFFIX.get(args.output.suffix.lower()) if args.output else "text")
    if not fmt:
        raise SpecError("unknown output suffix: specify --format")
    zh = args.lang in ("zh", "zh-CN")
    warnings = [conflict(result, w, zh=zh) for w in result.windows if w.miss]
    if fmt == "text" and zh:
        return text_report(result, zh=True), warnings
    return _RENDER[fmt](result), warnings


def _write(path: Path, source: Path | None, data: bytes, force: bool) -> None:
    if path.is_symlink():
        raise SpecError("output cannot be a symbolic link")
    if path.exists():
        if not path.is_file():
            raise SpecError("output must be a regular file")
        if source is not None and path.samefile(source):
            raise SpecError("refusing to replace input")
        if not force:
            raise SpecError(f"{path}: already exists; choose a new name or use --force")
    # Stage beside the destination. Publish with an exclusive hard link unless
    # replacement was explicitly allowed, so a competing writer cannot win a race.
    fd, staging = tempfile.mkstemp(dir=path.parent, prefix=".takeboard-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
        if force:
            os.replace(staging, path)
        else:
            os.link(staging, path)
    finally:
        Path(staging).unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    tokens = sys.argv[1:] if argv is None else argv
    if "--help-zh" in tokens:
        sys.stdout.write(_help_zh())
        return 0
    args = _parser().parse_args(tokens)
    try:
        if args.force and args.output is None:
            raise SpecError("--force requires --output")
        report, warnings = _render(args)
        if args.output:
            _write(args.output, args.input, report.encode("utf-8"), args.force)
        else:
            sys.stdout.write(report)
        for warning in warnings:
            print("takeboard: " + warning, file=sys.stderr)
        return 1 if warnings else 0
    except (SpecError, OSError, UnicodeError) as exc:
        print(f"takeboard: {exc}", file=sys.stderr)
        return 2


def entry() -> int:
    # Keep redirected reports UTF-8 (including Windows) and avoid CRCRLF in CSV.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace", newline="")
    return main()
