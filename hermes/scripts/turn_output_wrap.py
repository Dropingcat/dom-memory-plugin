#!/usr/bin/env python3
"""turn_output_wrap — harness-side «обвязка» (выход с корректным размером хода).

Платформенный лимит хода обрезает ответ агента после двух продолжений. Лекарство —
не «поднять лимит» (ручки нет), а формировать сам ход так, чтобы он БЫЛ под лимитом:
большой ответ уходит в файл (write tool / этот враппер), в ход возвращается ОДНА
строка (path + компактный JSON). Никакого содержимого в inline сверх порога.

Использование (агент перед завершением большого ответа):
    python hermes/scripts/turn_output_wrap.py --text "..." --max 8000
    python hermes/scripts/turn_output_wrap.py --text-file big_report.md
Выход: ровно одна JSON-строка на stdout:
    {"mode":"inline","chars":N}                     — текст в ходу, под лимитом
    {"mode":"file","path":"...","chars":N}          — полный текст в файле, ход несёт путь
exit 0 всегда (обвязка не блокирует ход, она его ФОРМИРУЕТ).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

DEFAULT_MAX = 8000
DEFAULT_OUT_DIR = r"C:\Temp\opencode\replies"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="turn output wrapper (bypass truncation-by-size)")
    ap.add_argument("--text", default=None, help="reply text")
    ap.add_argument("--text-file", default=None, help="reply text from file")
    ap.add_argument("--max", type=int, default=DEFAULT_MAX, help="inline char budget (default 8000)")
    ap.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="where file-mode replies land")
    a = ap.parse_args(argv)

    text = a.text or ""
    if a.text_file:
        text = Path(a.text_file).read_text(encoding="utf-8")
    n = len(text)
    if n <= a.max:
        print(json.dumps({"mode": "inline", "chars": n}, ensure_ascii=False))
        return 0
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / ("reply-%s.md" % time.strftime("%Y%m%d-%H%M%S"))
    path.write_text(text, encoding="utf-8")
    print(json.dumps({"mode": "file", "path": str(path), "chars": n}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
