# -*- coding: utf-8 -*-
"""Find the exact byte pattern + code page that maps 'Khuyên' -> 'KhuyĂªn' etc."""
import codecs

PATH = r"D:\Code Demo\lut2\electron-app\renderer\app.js"
raw = open(PATH, "rb").read()
print("BOM:", raw[:3] == b"\xef\xbb\xbf", "| first bytes:", raw[:8].hex(" "))

# locate 'Khuy' and hexdump 24 bytes from there
i = raw.find(b"Khuy")
print("bytes at 'Khuy':", raw[i:i+20].hex(" "))
print("as utf-8 decode :", raw[i:i+20].decode("utf-8", errors="replace"))

text = raw.decode("utf-8-sig")

# 1) Which single/multi-byte cp decodes UTF-8 'Khuyên' into the corrupted form?
targets = ["Khuyên", "dùng", "Tệp", "hướng dẫn", "quá trình", "chọn"]
cps = ["cp1252","cp1254","latin-1","iso-8859-2","iso-8859-9","iso-8859-13","iso-8859-15",
       "cp1250","cp1251","cp1253","cp1255","cp1256","cp1257","cp1258","cp874",
       "cp437","cp850","cp852","cp855","cp857","cp860","cp861","cp862","cp863","cp864",
       "cp865","cp866","cp869","mac-roman","mac-centraleurope","mac-iceland","mac-croatian",
       "mac-romanian","mac-turkish","koi8-r","koi8-u","gbk","gb18030","big5","big5hkscs",
       "shift_jis","euc_jp","euc_kr","cp65001","utf_7"]
print("\n== forward test: utf8(word).decode(cp) == corrupted? ==")
for cp in cps:
    try:
        hits = sum(t.encode("utf-8").decode(cp, errors="strict") in text for t in targets)
    except (UnicodeDecodeError, LookupError):
        continue
    if hits:
        sample = targets[0].encode("utf-8").decode(cp, errors="replace")
        print(f"{cp:18s} hits={hits}  'Khuyên'-> {sample!r}")

# 2) Reverse test: encode(cp) then utf8-decode, stripping BOM
print("\n== reverse test: text.encode(cp).decode('utf-8') ==")
body = text.lstrip("\ufeff")
for cp in cps:
    try:
        fixed = body.encode(cp, errors="strict").decode("utf-8", errors="strict")
    except (UnicodeEncodeError, UnicodeDecodeError, LookupError):
        continue
    hits = sum(w in fixed for w in targets)
    print(f"{cp:18s} OK hits={hits}  line67={fixed.splitlines()[66]!r}")