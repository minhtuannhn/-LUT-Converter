#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""JSON bridge giua Electron va lut_core.

Nhan mot dong JSON (UTF-8) tu stdin, tra mot dong JSON ket qua ra stdout.
Cau lenh ho tro: info | convert_batch | smooth_batch | preview
"""
import base64
import io
import json
import os
import sys
import traceback
from pathlib import Path

# Tim thu muc chua lut_core.py (dev: electron-app, packaged: resources/app)
ROOT = Path(__file__).resolve().parent.parent
if not (ROOT / "lut_core.py").exists():
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

import lut_core  # noqa: E402
from PIL import Image  # noqa: E402

MAX_PREVIEW_DIM = 1200


def _png_data_url(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _load_preview_image(path: str | None) -> Image.Image:
    """Tai anh xem truoc; neu khong co tao do hoa dong test giong app.py."""
    if path:
        img = Image.open(path)
        img = img.convert("RGB")
    else:
        # Gradient test: cac bang mau chuyen nhe
        w, h = 900, 450
        img = Image.new("RGB", (w, h))
        px = img.load()
        for y in range(h):
            for x in range(w):
                band = int(x / w * 8)
                r = int(255 * x / w)
                g = int(255 * y / h)
                b = ((band % 4) * 85)
                px[x, y] = (r, g, b)
    if max(img.size) > MAX_PREVIEW_DIM:
        img.thumbnail((MAX_PREVIEW_DIM, MAX_PREVIEW_DIM), Image.LANCZOS)
    return img


def cmd_info(req: dict) -> dict:
  path = req["path"]
  lut, meta = lut_core.load_lut(path)
  ext = Path(path).suffix.lower()
  fmt = {".xmp": "XMP", ".cube": "CUBE", ".3dl": "3DL"}.get(ext, ext)
  return {
      "ok": True,
      "path": str(path),
      "format": fmt,
      "size": lut.size,
      "title": lut.title or "",
      "meta": meta,
  }


def cmd_convert_batch(req: dict) -> dict:
  files = req.get("files", [])
  opts = req.get("options", {})
  target_ext = (opts.get("target_ext") or ".xmp").lower()
  target_size = opts.get("target_size")  # None = giu nguyen
  bit_depth = int(opts.get("bit_depth_3dl", 12))
  cluster = opts.get("cluster", "")
  copyright_text = opts.get("copyright", "")
  contact_info = opts.get("contact", "")
  supports_amount = bool(opts.get("supports_amount", True))

  results, errors = [], []
  for src in files:
    src_p = Path(src)
    try:
      stem = src_p.stem
      # ten dau ra cung duoi, dung thu muc cua file nguon neu khong chi dinh
      out_dir = opts.get("out_dir") or str(src_p.parent)
      dst = Path(out_dir) / (stem + target_ext)
      # trung duong dan -> them vuoi
      if dst.resolve() == src_p.resolve():
          if target_size:
              dst = dst.with_name(f"{stem}_{target_size}x{target_size}x{target_size}{target_ext}")
          else:
              dst = dst.with_name(f"{stem}_converted{target_ext}")
      info = lut_core.convert_file(
          src_p, dst,
          target_size=target_size,
          bit_depth_3dl=bit_depth,
          cluster=cluster,
          copyright_text=copyright_text,
          contact_info=contact_info,
          supports_amount=supports_amount,
      )
      results.append(info)
    except Exception as exc:  # noqa: BLE001
      errors.append({"src": str(src), "error": str(exc)})
  return {"ok": True, "results": results, "errors": errors}


def cmd_smooth_batch(req: dict) -> dict:
  files = req.get("files", [])
  opts = req.get("options", {})
  strength = float(opts.get("strength", 0.35))
  protect_edges = bool(opts.get("protect_edges", True))
  target_size = opts.get("target_size")
  use_tricubic = bool(opts.get("use_tricubic", True))
  bit_depth = int(opts.get("bit_depth_3dl", 12))
  out_dir = opts.get("out_dir") or ""

  results, errors = [], []
  for src in files:
    src_p = Path(src)
    try:
      ext = src_p.suffix.lower()
      folder = Path(out_dir) if out_dir else src_p.parent
      dst = folder / (src_p.stem + "_smooth" + ext)
      info = lut_core.smooth_file(
          src_p, dst,
          strength=strength,
          protect_edges=protect_edges,
          target_size=target_size,
          use_tricubic=use_tricubic,
          bit_depth_3dl=bit_depth,
      )
      results.append(info)
    except Exception as exc:  # noqa: BLE001
      errors.append({"src": str(src), "error": str(exc)})
  return {"ok": True, "results": results, "errors": errors}


def cmd_preview(req: dict) -> dict:
  """Tra ve anh truoc (LUT goc) va anh sau (LUT da lam muot)."""
  lut_path = req["lut_path"]
  image_path = req.get("image_path")
  strength = float(req.get("strength", 0.35))
  protect_edges = bool(req.get("protect_edges", True))
  target_size = req.get("target_size")
  use_tricubic = bool(req.get("use_tricubic", True))

  lut, _meta = lut_core.load_lut(lut_path)
  img = _load_preview_image(image_path)

  # Anh truoc: dung LUT goc (resample neu can)
  before_lut = lut
  if target_size and target_size != lut.size:
      before_lut = (
          lut_core.resample_lut_tricubic(lut, target_size)
          if use_tricubic else lut_core.resample_lut(lut, target_size)
      )
  before_img = lut_core.apply_lut_to_image(img, before_lut)

  # Anh sau: lam muot
  after_lut = before_lut
  after_lut = lut_core.smooth_lut(after_lut, strength=strength, protect_edges=protect_edges)
  after_img = lut_core.apply_lut_to_image(img, after_lut)

  return {
      "ok": True,
      "width": img.size[0],
      "height": img.size[1],
      "before": _png_data_url(before_img),
      "after": _png_data_url(after_img),
  }


HANDLERS = {
    "info": cmd_info,
    "convert_batch": cmd_convert_batch,
    "smooth_batch": cmd_smooth_batch,
    "preview": cmd_preview,
}


def main() -> int:
  try:
    line = sys.stdin.buffer.read().decode("utf-8")
    req = json.loads(line)
    cmd = req.get("cmd")
    handler = HANDLERS.get(cmd)
    if handler is None:
        raise ValueError(f"Lenh khong ho tro: {cmd}")
    resp = handler(req)
  except Exception as exc:  # noqa: BLE001
    resp = {"ok": False, "error": str(exc), "trace": traceback.format_exc()}
  sys.stdout.buffer.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
  sys.stdout.buffer.flush()
  return 0


if __name__ == "__main__":
  sys.exit(main())