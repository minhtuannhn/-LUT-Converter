# -*- coding: utf-8 -*-
"""Repair UTF-8->cp1258 mojibake in the Electron app's app.js files.

The corruption: original UTF-8 bytes were decoded as cp1258 (with undefined
bytes 0x81/0x8D/0x8F/0x90/0x9D mapped to C1 control chars) and re-saved as
UTF-8. Reversal: chars with ord < 0x100 -> that byte; chars >= 0x100 ->
cp1258 encode; join; decode as UTF-8. BOM preserved.
"""
import pathlib
import sys

TARGETS = [
    pathlib.Path(r"D:\Code Demo\lut2\electron-app\renderer\app.js"),
    pathlib.Path(r"D:\Code Demo\lut2\electron-app\dist\LUT Studio-win32-x64\resources\app\renderer\app.js"),
]

def unmojibake(text: str) -> str:
    out = bytearray()
    for c in text:
        o = ord(c)
        if o < 0x100:
            out.append(o)
        else:
            out += c.encode("cp1258")
    return out.decode("utf-8")  # raises if reversal is wrong

for path in TARGETS:
    raw = path.read_bytes()
    bom = raw[:3] == b"\xef\xbb\xbf"
    body = raw[3:].decode("utf-8") if bom else raw.decode("utf-8")

    # Safety: only touch files that actually look corrupted.
    if not any(0x80 <= ord(c) <= 0x9F for c in body):
        print(f"SKIP (no corruption): {path}")
        continue

    fixed = unmojibake(body)

    # Post-checks before writing.
    assert not any(0x80 <= ord(c) <= 0x9F for c in fixed), f"C1 chars remain in {path}"
    for w in ("Khuyên", "dùng", "CHUYỂN ĐỔI", "tệp"):
        assert w in fixed, f"missing expected word {w!r} in {path}"

    out_bytes = fixed.encode("utf-8")
    if bom:
        out_bytes = b"\xef\xbb\xbf" + out_bytes
    path.write_bytes(out_bytes)
    print(f"FIXED: {path} (BOM={bom}, {len(raw)} -> {len(out_bytes)} bytes)")

print("All done.")