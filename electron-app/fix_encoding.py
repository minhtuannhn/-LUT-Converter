# -*- coding: utf-8 -*-
"""Detect and reverse mojibake (UTF-8 bytes decoded as a Western code page)."""
import sys

PATH = r"D:\Code Demo\lut2\electron-app\renderer\app.js"
CPS = ["cp1252", "cp1254", "latin-1", "cp1258", "cp874", "cp1250",
       "cp1251", "cp1253", "cp1255", "cp1256", "cp1257"]

raw = open(PATH, "rb").read()
text = raw.decode("utf-8")  # file is valid UTF-8 containing mojibake chars

print("== sample line 67 repr ==")
line67 = text.splitlines()[66]
print(repr(line67))

print("\n== candidate reversals ==")
for cp in CPS:
    try:
        fixed = text.encode(cp, errors="strict").decode("utf-8", errors="strict")
    except (UnicodeEncodeError, UnicodeDecodeError) as e:
        print(f"{cp:10s} FAIL: {type(e).__name__}: {e}")
        continue
    # score: does it contain proper Vietnamese words?
    hits = sum(w in fixed for w in ("Khuyên", "dùng", "Tệp", "chọn", "quá trình"))
    bad = sum(fixed.count(ch) for ch in "ĂÂÃ»â‘")  # leftover mojibake markers
    print(f"{cp:10s} OK  hits={hits} leftover_mojibake={bad}")
    if hits >= 3 and bad == 0:
        print(f"   -> {fixed.splitlines()[66]!r}")

print("\n== non-ascii chars present in current file ==")
chars = sorted(set(ch for ch in text if ord(ch) > 127))
print(" ".join(f"U+{ord(ch):04X}({ch})" for ch in chars))