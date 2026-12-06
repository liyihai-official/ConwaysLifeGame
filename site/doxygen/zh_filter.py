#!/usr/bin/env python3
"""Doxygen INPUT_FILTER for the Chinese API reference.

Doxygen runs `zh_filter.py <file>` and documents what it prints. Each `///`
comment block (a structural command such as @brief or @param plus its
continuation lines) whose English text is in comments_zh.json is replaced by
the Chinese text; everything else, code included, passes through unchanged.
The line count never changes, so line numbers still match the source.

    python3 zh_filter.py --extract FILE...   # list the blocks as a JSON skeleton
"""
import json
import re
import sys
from pathlib import Path

DOC = re.compile(r"^(\s*///)(.*)$")
# Commands that start a new block; inline ones (@c, @p, ...) continue a block.
STRUCTURAL = re.compile(r"@(brief|param|tparam|returns?|note|file|author|date|version|details|warning|see)\b")
SKIP = re.compile(r"@(file|author|date|version)\b")


def blocks(lines):
    """[(first, last, text)] for every doc-comment block, 0-based inclusive."""
    found, current = [], None
    for index, line in enumerate(lines):
        match = DOC.match(line)
        body = match.group(2).strip() if match else ""
        if not body or body.strip("/") == "":
            if current:
                found.append(current)
            current = None
            continue
        if current is None or STRUCTURAL.match(body):
            if current:
                found.append(current)
            current = [index, index, [body]]
        else:
            current[1] = index
            current[2].append(body)
    if current:
        found.append(current)
    return [(a, b, re.sub(r"\s+", " ", " ".join(parts)).strip()) for a, b, parts in found]


def translate(path, table):
    lines = Path(path).read_text(encoding="utf-8").split("\n")
    for first, last, text in blocks(lines):
        chinese = table.get(text)
        if not chinese:
            continue
        lines[first] = DOC.match(lines[first]).group(1) + " " + chinese
        for k in range(first + 1, last + 1):
            lines[k] = DOC.match(lines[k]).group(1)
    return "\n".join(lines)


def main(argv):
    if argv and argv[0] == "--extract":
        keys = {}
        for path in argv[1:]:
            for _, _, text in blocks(Path(path).read_text(encoding="utf-8").split("\n")):
                if not SKIP.match(text):
                    keys.setdefault(text, "")
        json.dump(keys, sys.stdout, ensure_ascii=False, indent=1)
        return
    table = json.loads(Path(__file__).with_name("comments_zh.json").read_text(encoding="utf-8"))
    sys.stdout.write(translate(argv[0], table))


if __name__ == "__main__":
    main(sys.argv[1:])
