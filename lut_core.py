"""Core 3D LUT codecs for Adobe Camera Raw .xmp, .cube, and .3dl formats."""

from __future__ import annotations

import hashlib
import math
import struct
import uuid
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

# Adobe Camera Raw Base85 alphabet (XML-safe Z85 variant: &, <, > -> `, ', |)
ACR_B85_ALPHABET = (
    "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    ".-:+=^!/*?`'|()[]{}@%$#"
)
_B85_DECODE_MAP = {ch: idx for idx, ch in enumerate(ACR_B85_ALPHABET)}

CRS_NS = "http://ns.adobe.com/camera-raw-settings/1.0/"
RDF_NS = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
X_NS = "adobe:ns:meta/"

_DEFAULT_FOOTER = (0, 1, 0, 0, 0, 0, 2.0)


@dataclass
class Lut3D:
  """Canonical 3D LUT stored in R-outer, G-middle, B-inner order (B fastest)."""

  size: int
  # Flattened list of (r, g, b) floats in [0.0, 1.0], length == size ** 3
  data: list[tuple[float, float, float]]
  title: str = ""
  domain_min: tuple[float, float, float] = (0.0, 0.0, 0.0)
  domain_max: tuple[float, float, float] = (1.0, 1.0, 1.0)


def decode_acr_base85(text: str) -> bytes:
  """Decode Adobe Camera Raw's little-endian Base85 string into bytes."""
  raw = bytearray()
  n = len(text)
  for i in range(0, n, 5):
    chunk = text[i : i + 5]
    if len(chunk) < 2:
      raise ValueError("Invalid Base85 chunk length")
    val = 0
    mult = 1
    for ch in chunk:
      if ch not in _B85_DECODE_MAP:
        raise ValueError(f"Invalid Base85 character: {ch!r}")
      val += _B85_DECODE_MAP[ch] * mult
      mult *= 85
    raw.extend(struct.pack("<I", val)[: len(chunk) - 1])
  return bytes(raw)


def encode_acr_base85(data: bytes) -> str:
  """Encode bytes into Adobe Camera Raw's little-endian Base85 string."""
  out: list[str] = []
  n = len(data)
  for i in range(0, n, 4):
    chunk = data[i : i + 4]
    k = len(chunk)
    padded = chunk + b"\x00" * (4 - k)
    val = struct.unpack("<I", padded)[0]
    chars: list[str] = []
    for _ in range(k + 1):
      val, rem = divmod(val, 85)
      chars.append(ACR_B85_ALPHABET[rem])
    out.append("".join(chars))
  return "".join(out)


def _clamp01(v: float) -> float:
  if v < 0.0:
    return 0.0
  if v > 1.0:
    return 1.0
  return v


def resample_lut(lut: Lut3D, target_size: int) -> Lut3D:
  """Resample a 3D LUT to target_size using trilinear interpolation."""
  if lut.size == target_size:
    return Lut3D(
        size=lut.size,
        data=list(lut.data),
        title=lut.title,
        domain_min=lut.domain_min,
        domain_max=lut.domain_max,
    )
  if target_size < 2:
    raise ValueError("target_size must be >= 2")

  src_n = lut.size
  src = lut.data
  out: list[tuple[float, float, float]] = []
  scale = (src_n - 1) / (target_size - 1)

  for ri in range(target_size):
    fr = ri * scale
    r0 = min(int(math.floor(fr)), src_n - 2)
    dr = fr - r0
    r1 = r0 + 1
    for gi in range(target_size):
      fg = gi * scale
      g0 = min(int(math.floor(fg)), src_n - 2)
      dg = fg - g0
      g1 = g0 + 1
      for bi in range(target_size):
        fb = bi * scale
        b0 = min(int(math.floor(fb)), src_n - 2)
        db = fb - b0
        b1 = b0 + 1

        c000 = src[(r0 * src_n + g0) * src_n + b0]
        c001 = src[(r0 * src_n + g0) * src_n + b1]
        c010 = src[(r0 * src_n + g1) * src_n + b0]
        c011 = src[(r0 * src_n + g1) * src_n + b1]
        c100 = src[(r1 * src_n + g0) * src_n + b0]
        c101 = src[(r1 * src_n + g0) * src_n + b1]
        c110 = src[(r1 * src_n + g1) * src_n + b0]
        c111 = src[(r1 * src_n + g1) * src_n + b1]

        rgb = [0.0, 0.0, 0.0]
        for ch in range(3):
          c00 = c000[ch] * (1.0 - db) + c001[ch] * db
          c01 = c010[ch] * (1.0 - db) + c011[ch] * db
          c10 = c100[ch] * (1.0 - db) + c101[ch] * db
          c11 = c110[ch] * (1.0 - db) + c111[ch] * db
          c0 = c00 * (1.0 - dg) + c01 * dg
          c1 = c10 * (1.0 - dg) + c11 * dg
          rgb[ch] = _clamp01(c0 * (1.0 - dr) + c1 * dr)
        out.append((rgb[0], rgb[1], rgb[2]))

  return Lut3D(
      size=target_size,
      data=out,
      title=lut.title,
      domain_min=lut.domain_min,
      domain_max=lut.domain_max,
  )


def _catmull_rom(p0: float, p1: float, p2: float, p3: float, t: float) -> float:
  """1D Catmull-Rom spline interpolation between p1 and p2 at t in [0, 1]."""
  t2 = t * t
  t3 = t2 * t
  return 0.5 * (
      (2.0 * p1)
      + (-p0 + p2) * t
      + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
      + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
  )


def resample_lut_tricubic(lut: Lut3D, target_size: int) -> Lut3D:
  """Resample a 3D LUT using smooth 3D Catmull-Rom (tricubic) interpolation."""
  if lut.size == target_size:
    return Lut3D(
        size=lut.size,
        data=list(lut.data),
        title=lut.title,
        domain_min=lut.domain_min,
        domain_max=lut.domain_max,
    )
  if target_size < 2:
    raise ValueError("target_size must be >= 2")

  src_n = lut.size
  src = lut.data
  scale = (src_n - 1) / (target_size - 1)

  def _at(r: int, g: int, b: int) -> tuple[float, float, float]:
    rc = 0 if r < 0 else (src_n - 1 if r >= src_n else r)
    gc = 0 if g < 0 else (src_n - 1 if g >= src_n else g)
    bc = 0 if b < 0 else (src_n - 1 if b >= src_n else b)
    return src[(rc * src_n + gc) * src_n + bc]

  out: list[tuple[float, float, float]] = []
  for ri in range(target_size):
    fr = ri * scale
    r1 = min(int(math.floor(fr)), src_n - 2)
    dr = fr - r1
    for gi in range(target_size):
      fg = gi * scale
      g1 = min(int(math.floor(fg)), src_n - 2)
      dg = fg - g1
      for bi in range(target_size):
        fb = bi * scale
        b1 = min(int(math.floor(fb)), src_n - 2)
        db = fb - b1

        r_vals = [0.0, 0.0, 0.0]
        for ch in range(3):
          col_r = [0.0, 0.0, 0.0, 0.0]
          for kr, rr in enumerate((r1 - 1, r1, r1 + 1, r1 + 2)):
            col_g = [0.0, 0.0, 0.0, 0.0]
            for kg, gg in enumerate((g1 - 1, g1, g1 + 1, g1 + 2)):
              p0 = _at(rr, gg, b1 - 1)[ch]
              p1 = _at(rr, gg, b1)[ch]
              p2 = _at(rr, gg, b1 + 1)[ch]
              p3 = _at(rr, gg, b1 + 2)[ch]
              col_g[kg] = _catmull_rom(p0, p1, p2, p3, db)
            col_r[kr] = _catmull_rom(
                col_g[0], col_g[1], col_g[2], col_g[3], dg
            )
          r_vals[ch] = _clamp01(
              _catmull_rom(col_r[0], col_r[1], col_r[2], col_r[3], dr)
          )
        out.append((r_vals[0], r_vals[1], r_vals[2]))

  return Lut3D(
      size=target_size,
      data=out,
      title=lut.title,
      domain_min=lut.domain_min,
      domain_max=lut.domain_max,
  )


def smooth_lut(
    lut: Lut3D,
    *,
    strength: float = 0.35,
    protect_edges: bool = True,
) -> Lut3D:
  """Apply 3D Gaussian-weighted Laplacian smoothing to reduce color banding.

  strength: 0.0 (no change) to 1.0 (strong smoothing).
  protect_edges: keeps 8 corners & 12 edges fixed and tapers near cube faces.
  """
  s = max(0.0, min(1.0, strength))
  if s == 0.0 or lut.size < 3:
    return Lut3D(
        size=lut.size,
        data=list(lut.data),
        title=lut.title,
        domain_min=lut.domain_min,
        domain_max=lut.domain_max,
    )

  n = lut.size
  # Scale iterations and per-step blend alpha smoothly with strength (s=1.0 flattens strongly)
  iterations = 1 + int(round(s * 6))
  base_alpha = 0.15 + 0.65 * s
  cur = list(lut.data)

  for _ in range(iterations):
    nxt = list(cur)
    for r in range(n):
      for g in range(n):
        for b in range(n):
          on_r = r == 0 or r == n - 1
          on_g = g == 0 or g == n - 1
          on_b = b == 0 or b == n - 1
          boundary_axes = int(on_r) + int(on_g) + int(on_b)

          if protect_edges:
            if boundary_axes >= 2:
              # 8 corners and 12 edges remain strictly fixed
              continue
            d_min = min(r, n - 1 - r, g, n - 1 - g, b, n - 1 - b)
            if d_min == 0:
              local_alpha = base_alpha * 0.25
            elif d_min == 1:
              local_alpha = base_alpha * 0.65
            else:
              local_alpha = base_alpha
          else:
            local_alpha = base_alpha

          # 6-neighbor 3D Laplacian average (clamped at cube boundaries)
          acc_r = 0.0
          acc_g = 0.0
          acc_b = 0.0
          count = 0
          for dr, dg, db in (
              (-1, 0, 0),
              (1, 0, 0),
              (0, -1, 0),
              (0, 1, 0),
              (0, 0, -1),
              (0, 0, 1),
          ):
            rr = r + dr
            gg = g + dg
            bb = b + db
            if 0 <= rr < n and 0 <= gg < n and 0 <= bb < n:
              vr, vg, vb = cur[(rr * n + gg) * n + bb]
              acc_r += vr
              acc_g += vg
              acc_b += vb
              count += 1

          if count > 0:
            idx = (r * n + g) * n + b
            cr, cg, cb = cur[idx]
            avg_r = acc_r / count
            avg_g = acc_g / count
            avg_b = acc_b / count
            nxt[idx] = (
                _clamp01(cr * (1.0 - local_alpha) + avg_r * local_alpha),
                _clamp01(cg * (1.0 - local_alpha) + avg_g * local_alpha),
                _clamp01(cb * (1.0 - local_alpha) + avg_b * local_alpha),
            )
    cur = nxt

  return Lut3D(
      size=n,
      data=cur,
      title=lut.title,
      domain_min=lut.domain_min,
      domain_max=lut.domain_max,
  )


# ---------------------------------------------------------------------------
# Adobe Camera Raw .xmp codec
# ---------------------------------------------------------------------------


def read_xmp(path: str | Path) -> tuple[Lut3D, dict[str, str]]:
  """Read an Adobe Camera Raw .xmp Look preset and extract its 3D LUT."""
  p = Path(path)
  tree = ET.parse(p)
  root = tree.getroot()
  desc = root.find(f".//{{{RDF_NS}}}Description")
  if desc is None:
    raise ValueError(f"No rdf:Description found in {p}")

  meta: dict[str, str] = {}
  rgb_table_id: str | None = None
  table_payload: str | None = None

  for k, v in desc.attrib.items():
    short = k.split("}")[-1] if "}" in k else k
    if short == "RGBTable":
      rgb_table_id = v.strip()
    elif short.startswith("Table_"):
      meta[short] = v
    else:
      meta[short] = v

  if not rgb_table_id:
    raise ValueError(f"No crs:RGBTable attribute found in {p}")

  table_key = f"Table_{rgb_table_id}"
  table_payload = meta.pop(table_key, None)
  if table_payload is None:
    raise ValueError(f"No crs:{table_key} attribute found in {p}")

  raw = decode_acr_base85(table_payload.strip())
  if len(raw) < 5:
    raise ValueError("Decoded Table payload is too short")

  uncomp_size = struct.unpack("<I", raw[:4])[0]
  dec = zlib.decompress(raw[4:])
  if len(dec) != uncomp_size:
    raise ValueError(
        f"Decompressed size mismatch: expected {uncomp_size}, got {len(dec)}"
    )

  md5_hex = hashlib.md5(dec).hexdigest().upper()
  if md5_hex != rgb_table_id.upper():
    raise ValueError(
        f"MD5 mismatch: RGBTable={rgb_table_id}, computed={md5_hex}"
    )

  ver1, ver2, channels, n = struct.unpack("<4I", dec[:16])
  if channels != 3 or n < 2:
    raise ValueError(f"Unsupported LUT header: {(ver1, ver2, channels, n)}")

  expected_lut_bytes = n * n * n * 3 * 2
  lut_bytes = dec[16 : 16 + expected_lut_bytes]
  if len(lut_bytes) != expected_lut_bytes:
    raise ValueError(
        f"Unexpected LUT byte length: {len(lut_bytes)} != {expected_lut_bytes}"
    )

  deltas = struct.unpack(f"<{n * n * n * 3}H", lut_bytes)
  data: list[tuple[float, float, float]] = []
  denom = n - 1
  id_table = [round(i * 65535 / denom) for i in range(n)]

  idx = 0
  for r in range(n):
    id_r = id_table[r]
    for g in range(n):
      id_g = id_table[g]
      for b in range(n):
        id_b = id_table[b]
        out_r = (id_r + deltas[idx]) & 0xFFFF
        out_g = (id_g + deltas[idx + 1]) & 0xFFFF
        out_b = (id_b + deltas[idx + 2]) & 0xFFFF
        data.append((out_r / 65535.0, out_g / 65535.0, out_b / 65535.0))
        idx += 3

  meta["RGBTable"] = rgb_table_id
  meta["LUTSize"] = str(n)
  return Lut3D(size=n, data=data, title=p.stem), meta


def write_xmp(
    lut: Lut3D,
    path: str | Path,
    *,
    cluster: str = "",
    copyright_text: str = "",
    contact_info: str = "",
    supports_amount: bool = True,
    preset_uuid: str | None = None,
) -> str:
  """Write a 3D LUT into an Adobe Camera Raw .xmp Look preset. Returns RGBTable MD5."""
  n = lut.size
  denom = n - 1
  id_table = [round(i * 65535 / denom) for i in range(n)]

  deltas = bytearray(n * n * n * 6)
  offset = 0
  idx = 0
  for r in range(n):
    id_r = id_table[r]
    for g in range(n):
      id_g = id_table[g]
      for b in range(n):
        id_b = id_table[b]
        out_r, out_g, out_b = lut.data[idx]
        u_r = round(_clamp01(out_r) * 65535)
        u_g = round(_clamp01(out_g) * 65535)
        u_b = round(_clamp01(out_b) * 65535)
        d_r = (u_r - id_r) & 0xFFFF
        d_g = (u_g - id_g) & 0xFFFF
        d_b = (u_b - id_b) & 0xFFFF
        struct.pack_into("<3H", deltas, offset, d_r, d_g, d_b)
        offset += 6
        idx += 1

  header = struct.pack("<4I", 1, 1, 3, n)
  footer = struct.pack("<6If", *_DEFAULT_FOOTER)
  raw_payload = header + bytes(deltas) + footer

  md5_hex = hashlib.md5(raw_payload).hexdigest().upper()
  compressed = zlib.compress(raw_payload, level=6)
  framed = struct.pack("<I", len(raw_payload)) + compressed
  b85_str = encode_acr_base85(framed)

  uid = (preset_uuid or uuid.uuid4().hex).upper()
  amt_str = "True" if supports_amount else "False"
  esc_map = {'"': "&quot;"}

  xml_lines = [
      '<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Adobe XMP Core 5.6-c140'
      ' 79.160451, 2017/05/06-01:08:21        ">',
      ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">',
      '  <rdf:Description rdf:about=""',
      '    xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"',
      '   crs:PresetType="Look"',
      f'   crs:Cluster="{escape(cluster, esc_map)}"',
      f'   crs:UUID="{uid}"',
      f'   crs:SupportsAmount="{amt_str}"',
      '   crs:SupportsColor="True"',
      '   crs:SupportsMonochrome="True"',
      '   crs:SupportsHighDynamicRange="True"',
      '   crs:SupportsNormalDynamicRange="True"',
      '   crs:SupportsSceneReferred="True"',
      '   crs:SupportsOutputReferred="True"',
      '   crs:CameraModelRestriction=""',
      f'   crs:Copyright="{escape(copyright_text, esc_map)}"',
      f'   crs:ContactInfo="{escape(contact_info, esc_map)}"',
      '   crs:Version="10.3"',
      '   crs:ProcessVersion="10.0"',
      '   crs:ConvertToGrayscale="False"',
      f'   crs:RGBTable="{md5_hex}"',
      f'   crs:Table_{md5_hex}="{b85_str}"',
      '   crs:HasSettings="True"/>',
      " </rdf:RDF>",
      "</x:xmpmeta>",
      "",
  ]
  Path(path).write_text("\n".join(xml_lines), encoding="utf-8")
  return md5_hex


# ---------------------------------------------------------------------------
# .cube 3D LUT codec
# ---------------------------------------------------------------------------


def read_cube(path: str | Path) -> Lut3D:
  """Read an Adobe/Iridas .cube 3D LUT file."""
  p = Path(path)
  title = p.stem
  size: int | None = None
  dmin = (0.0, 0.0, 0.0)
  dmax = (1.0, 1.0, 1.0)
  cube_entries: list[tuple[float, float, float]] = []

  with p.open("r", encoding="utf-8-sig", errors="replace") as f:
    for raw_line in f:
      line = raw_line.strip()
      if not line or line.startswith("#"):
        continue
      upper = line.upper()
      if upper.startswith("TITLE"):
        rest = line[5:].strip()
        if len(rest) >= 2 and rest[0] == '"' and rest[-1] == '"':
          rest = rest[1:-1]
        title = rest or title
      elif upper.startswith("LUT_3D_SIZE"):
        size = int(line.split()[1])
      elif upper.startswith("LUT_1D_SIZE"):
        raise ValueError("1D .cube LUTs are not supported (only 3D .cube LUTs)")
      elif upper.startswith("DOMAIN_MIN"):
        parts = line.split()
        dmin = (float(parts[1]), float(parts[2]), float(parts[3]))
      elif upper.startswith("DOMAIN_MAX"):
        parts = line.split()
        dmax = (float(parts[1]), float(parts[2]), float(parts[3]))
      elif upper.startswith("LUT_3D_INPUT_RANGE"):
        continue
      else:
        parts = line.split()
        if len(parts) == 3:
          cube_entries.append(
              (float(parts[0]), float(parts[1]), float(parts[2]))
          )

  if size is None:
    raise ValueError(f"Missing LUT_3D_SIZE in {p}")
  if len(cube_entries) != size**3:
    raise ValueError(
        f"Expected {size ** 3} entries in {p}, found {len(cube_entries)}"
    )

  # Normalize by domain_min / domain_max if non-standard
  spans = [
      (dmax[i] - dmin[i]) if abs(dmax[i] - dmin[i]) > 1e-9 else 1.0
      for i in range(3)
  ]

  # .cube is ordered with R fastest (B outer, G middle, R inner).
  # Convert to canonical order (R outer, G middle, B inner).
  canonical: list[tuple[float, float, float]] = [(0.0, 0.0, 0.0)] * (size**3)
  for b in range(size):
    for g in range(size):
      for r in range(size):
        src_idx = (b * size + g) * size + r
        dst_idx = (r * size + g) * size + b
        vr, vg, vb = cube_entries[src_idx]
        canonical[dst_idx] = (
            _clamp01((vr - dmin[0]) / spans[0]),
            _clamp01((vg - dmin[1]) / spans[1]),
            _clamp01((vb - dmin[2]) / spans[2]),
        )

  return Lut3D(
      size=size,
      data=canonical,
      title=title,
      domain_min=dmin,
      domain_max=dmax,
  )


def write_cube(
    lut: Lut3D, path: str | Path, *, title: str | None = None
) -> None:
  """Write a canonical 3D LUT to an Adobe/Iridas .cube file."""
  n = lut.size
  lut_title = title or lut.title or Path(path).stem
  lines = [
      f'TITLE "{lut_title}"',
      f"LUT_3D_SIZE {n}",
      "DOMAIN_MIN 0.0 0.0 0.0",
      "DOMAIN_MAX 1.0 1.0 1.0",
      "",
  ]
  # .cube requires R fastest (B outer, G middle, R inner)
  for b in range(n):
    for g in range(n):
      for r in range(n):
        vr, vg, vb = lut.data[(r * n + g) * n + b]
        lines.append(f"{vr:.6f} {vg:.6f} {vb:.6f}")

  Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# .3dl (Autodesk / Lustre) 3D LUT codec
# ---------------------------------------------------------------------------


def _infer_3dl_max(max_val: int) -> int:
  for bits in (8, 10, 12, 14, 16):
    limit = (1 << bits) - 1
    if max_val <= limit:
      return limit
  return 65535


def read_3dl(path: str | Path) -> Lut3D:
  """Read an Autodesk/Lustre .3dl 3D LUT file."""
  p = Path(path)
  rows: list[list[int]] = []
  shaper_len: int | None = None

  with p.open("r", encoding="utf-8-sig", errors="replace") as f:
    for raw_line in f:
      line = raw_line.strip()
      if not line or line.startswith("#"):
        continue
      upper = line.upper()
      if upper.startswith("3DMESH") or upper.startswith("MESH"):
        continue
      parts = line.split()
      if not all(part.lstrip("-").isdigit() for part in parts):
        continue
      nums = [int(x) for x in parts]
      if len(nums) > 3 and shaper_len is None:
        shaper_len = len(nums)
      elif len(nums) == 3:
        rows.append(nums)

  if not rows:
    raise ValueError(f"No 3D LUT entries found in {p}")

  if shaper_len is not None and shaper_len**3 == len(rows):
    n = shaper_len
  else:
    n = round(len(rows) ** (1 / 3))
    if n**3 != len(rows):
      raise ValueError(
          f"Entry count {len(rows)} in {p} is not a valid N^3 cube"
      )

  max_found = max(max(row) for row in rows)
  scale_max = _infer_3dl_max(max_found)

  # .3dl standard order is B fastest (R outer, G middle, B inner), same as canonical
  data = [
      (
          _clamp01(r / scale_max),
          _clamp01(g / scale_max),
          _clamp01(b / scale_max),
      )
      for r, g, b in rows
  ]
  return Lut3D(size=n, data=data, title=p.stem)


def write_3dl(lut: Lut3D, path: str | Path, *, bit_depth: int = 12) -> None:
  """Write a canonical 3D LUT to an Autodesk/Lustre .3dl file."""
  if bit_depth not in (10, 12, 16):
    raise ValueError("bit_depth must be 10, 12, or 16")

  n = lut.size
  out_max = (1 << bit_depth) - 1
  # Standard 10-bit input shaper header (0..1023)
  shaper = " ".join(str(round(i * 1023 / (n - 1))) for i in range(n))
  lines = [
      f"# Created from {lut.title or Path(path).stem}",
      "3DMESH",
      f"Mesh {n} {bit_depth}",
      shaper,
  ]
  for vr, vg, vb in lut.data:
    ir = round(_clamp01(vr) * out_max)
    ig = round(_clamp01(vg) * out_max)
    ib = round(_clamp01(vb) * out_max)
    lines.append(f"{ir} {ig} {ib}")

  Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# High-level conversion dispatcher
# ---------------------------------------------------------------------------


def load_lut(path: str | Path) -> tuple[Lut3D, dict[str, str]]:
  """Load a .xmp, .cube, or .3dl file based on its extension."""
  p = Path(path)
  ext = p.suffix.lower()
  if ext == ".xmp":
    return read_xmp(p)
  if ext == ".cube":
    return read_cube(p), {}
  if ext == ".3dl":
    return read_3dl(p), {}
  raise ValueError(f"Unsupported input format: {ext}")


def convert_file(
    src_path: str | Path,
    dst_path: str | Path,
    *,
    target_size: int | None = None,
    bit_depth_3dl: int = 12,
    cluster: str = "",
    copyright_text: str = "",
    contact_info: str = "",
    supports_amount: bool = True,
) -> dict[str, str]:
  """Convert between .xmp, .cube, and .3dl. Returns conversion summary info."""
  src = Path(src_path)
  dst = Path(dst_path)
  lut, src_meta = load_lut(src)

  orig_size = lut.size
  if target_size is not None and target_size != lut.size:
    lut = resample_lut(lut, target_size)

  dst.parent.mkdir(parents=True, exist_ok=True)
  ext = dst.suffix.lower()
  info: dict[str, str] = {
      "src": str(src),
      "dst": str(dst),
      "orig_size": str(orig_size),
      "out_size": str(lut.size),
  }

  if ext == ".xmp":
    md5_hex = write_xmp(
        lut,
        dst,
        cluster=cluster or src_meta.get("Cluster", ""),
        copyright_text=copyright_text or src_meta.get("Copyright", ""),
        contact_info=contact_info or src_meta.get("ContactInfo", ""),
        supports_amount=supports_amount,
    )
    info["rgb_table"] = md5_hex
  elif ext == ".cube":
    write_cube(lut, dst, title=lut.title or src.stem)
  elif ext == ".3dl":
    write_3dl(lut, dst, bit_depth=bit_depth_3dl)
  else:
    raise ValueError(f"Unsupported output format: {ext}")

  return info


def smooth_file(
    src_path: str | Path,
    dst_path: str | Path,
    *,
    strength: float = 0.35,
    protect_edges: bool = True,
    target_size: int | None = None,
    use_tricubic: bool = True,
    bit_depth_3dl: int = 12,
) -> dict[str, str]:
  """Smooth a LUT/XMP file and write it out in the exact same format."""
  src = Path(src_path)
  dst = Path(dst_path)
  if src.suffix.lower() != dst.suffix.lower():
    raise ValueError("Output format must match input format for smoothing")

  lut, src_meta = load_lut(src)
  orig_size = lut.size
  if target_size is not None and target_size != lut.size:
    lut = (
        resample_lut_tricubic(lut, target_size)
        if use_tricubic
        else resample_lut(lut, target_size)
    )

  lut = smooth_lut(lut, strength=strength, protect_edges=protect_edges)
  dst.parent.mkdir(parents=True, exist_ok=True)
  ext = src.suffix.lower()
  info: dict[str, str] = {
      "src": str(src),
      "dst": str(dst),
      "orig_size": str(orig_size),
      "out_size": str(lut.size),
  }

  if ext == ".xmp":
    supports_amt = src_meta.get("SupportsAmount", "True").lower() != "false"
    md5_hex = write_xmp(
        lut,
        dst,
        cluster=src_meta.get("Cluster", ""),
        copyright_text=src_meta.get("Copyright", ""),
        contact_info=src_meta.get("ContactInfo", ""),
        supports_amount=supports_amt,
    )
    info["rgb_table"] = md5_hex
  elif ext == ".cube":
    write_cube(lut, dst, title=lut.title or src.stem)
  elif ext == ".3dl":
    write_3dl(lut, dst, bit_depth=bit_depth_3dl)
  else:
    raise ValueError(f"Unsupported format: {ext}")

  return info


def apply_lut_to_image(
    image,
    lut: Lut3D,
):
  """Apply a 3D LUT to a PIL Image using fast vectorized trilinear interpolation."""
  import numpy as np
  from PIL import Image

  rgb_img = image.convert("RGB")
  arr = np.asarray(rgb_img, dtype=np.float32) / 255.0
  n = lut.size
  table = np.asarray(lut.data, dtype=np.float32).reshape((n, n, n, 3))

  scaled = np.clip(arr, 0.0, 1.0) * (n - 1)
  idx0 = np.floor(scaled).astype(np.int32)
  idx0 = np.minimum(idx0, n - 2)
  d = scaled - idx0

  r0, g0, b0 = idx0[..., 0], idx0[..., 1], idx0[..., 2]
  r1, g1, b1 = r0 + 1, g0 + 1, b0 + 1
  dr = d[..., 0:1]
  dg = d[..., 1:2]
  db = d[..., 2:3]

  c000 = table[r0, g0, b0]
  c001 = table[r0, g0, b1]
  c010 = table[r0, g1, b0]
  c011 = table[r0, g1, b1]
  c100 = table[r1, g0, b0]
  c101 = table[r1, g0, b1]
  c110 = table[r1, g1, b0]
  c111 = table[r1, g1, b1]

  c00 = c000 * (1.0 - db) + c001 * db
  c01 = c010 * (1.0 - db) + c011 * db
  c10 = c100 * (1.0 - db) + c101 * db
  c11 = c110 * (1.0 - db) + c111 * db

  c0 = c00 * (1.0 - dg) + c01 * dg
  c1 = c10 * (1.0 - dg) + c11 * dg

  out = np.clip(c0 * (1.0 - dr) + c1 * dr, 0.0, 1.0)
  out_u8 = np.round(out * 255.0).astype(np.uint8)
  return Image.fromarray(out_u8, mode="RGB")
