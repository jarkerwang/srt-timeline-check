"""Check an SRT file for timing and subtitle block problems."""

import argparse
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

TIMESTAMP = r"[0-9]{2}:[0-5][0-9]:[0-5][0-9],[0-9]{3}"
TIMELINE = re.compile(rf"({TIMESTAMP})\s*-->\s*({TIMESTAMP})")
DEFAULT_MIN_MS = 500
DEFAULT_MAX_MS = 8000


@dataclass(frozen=True)
class Cue:
    line: int
    start: int
    end: int


def blocks(text: str) -> Iterator[tuple[int, list[str]]]:
    """Yield each subtitle block and its starting line in the file."""
    current: list[str] = []
    start_line = 1
    for line_number, line in enumerate(text.splitlines(), start=1):
        if line.strip():
            if not current:
                start_line = line_number
            current.append(line)
        elif current:
            yield start_line, current
            current = []
    if current:
        yield start_line, current


def to_milliseconds(value: str) -> int:
    hours, minutes, seconds, milliseconds = map(int, re.split(r"[:,]", value))
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + milliseconds


def check_srt(text: str, min_ms: int, max_ms: int) -> tuple[int, list[tuple[int, str]]]:
    issues: list[tuple[int, str]] = []
    cues: list[Cue] = []
    count = 0

    for number_line, block in blocks(text):
        count += 1
        if not re.fullmatch(r"[0-9]+", block[0].strip()):
            issues.append((number_line, "[字幕编号异常] 第一行应填写数字编号。"))
        if len(block) < 2:
            issues.append((number_line, "[时间码异常] 字幕块缺少时间轴行。"))
            continue
        line = number_line + 1
        if len(block) == 2:
            issues.append((line, "[字幕为空] 时间轴下方缺少字幕正文。"))

        match = TIMELINE.fullmatch(block[1].strip())
        if not match:
            issues.append((line, "[时间码异常] 请使用 HH:MM:SS,mmm --> HH:MM:SS,mmm。"))
            continue
        start = to_milliseconds(match[1])
        end = to_milliseconds(match[2])
        if end <= start:
            issues.append((line, "[时间码异常] 结束时间必须晚于开始时间。"))
            continue

        if cues and start < cues[-1].start:
            issues.append((line, f"[时间轴乱序] 开始时间早于第 {cues[-1].line} 行的字幕。"))
        cues.append(Cue(line, start, end))

        duration = end - start
        if not min_ms <= duration <= max_ms:
            issues.append((line, f"[时长异常] {duration} 毫秒超出 {min_ms}–{max_ms} 毫秒范围。"))

    # The cue with the latest end is a witness for any new overlap, even for nested cues.
    latest: Cue | None = None
    for cue in sorted(cues, key=lambda item: item.start):
        if latest and cue.start < latest.end:
            issues.append((cue.line, f"[字幕重叠] 与第 {latest.line} 行的字幕重叠。"))
        if latest is None or cue.end > latest.end:
            latest = cue

    return count, sorted(issues, key=lambda issue: issue[0])


def main() -> int:
    parser = argparse.ArgumentParser(description="检查 SRT 字幕时间轴。")
    parser.add_argument("srt_file", type=Path, metavar="SRT", help="UTF-8 SRT 文件路径")
    parser.add_argument(
        "--min-ms", type=int, default=DEFAULT_MIN_MS,
        help="允许的最短字幕时长（毫秒，默认 %(default)s）",
    )
    parser.add_argument(
        "--max-ms", type=int, default=DEFAULT_MAX_MS,
        help="允许的最长字幕时长（毫秒，默认 %(default)s）",
    )
    parser.add_argument("--version", action="version", version="srt-timeline-check 0.1.0")
    args = parser.parse_args()
    if not 1 <= args.min_ms <= args.max_ms:
        parser.error("时长范围须满足 1 ≤ 最短时长 ≤ 最长时长。")

    try:
        source = args.srt_file.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        print("无法读取字幕。请将 SRT 另存为 UTF-8 后重试。", file=sys.stderr)
        return 2
    except (OSError, ValueError) as error:
        print(f"无法读取字幕。{error}", file=sys.stderr)
        return 2

    count, issues = check_srt(source, args.min_ms, args.max_ms)
    if not count:
        print("无法检查。SRT 没有字幕内容。", file=sys.stderr)
        return 2

    for line, message in issues:
        print(f"第 {line} 行 {message}")
    print(f"检查了 {count} 个字幕块，发现 {len(issues)} 项问题。")
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
