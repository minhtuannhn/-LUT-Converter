"""LUT Converter App (.xmp <-> .cube <-> .3dl) with Tkinter GUI and CLI."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from lut_core import (
    Lut3D,
    apply_lut_to_image,
    convert_file,
    load_lut,
    resample_lut_tricubic,
    smooth_file,
    smooth_lut,
)

SUPPORTED_EXTS = {".xmp", ".cube", ".3dl"}


def open_folder_in_explorer(folder: Path) -> None:
  """Open a folder in the OS file manager."""
  target = str(folder.resolve())
  if sys.platform == "win32":
    os.startfile(target)  # type: ignore[attr-defined]
  elif sys.platform == "darwin":
    subprocess.Popen(["open", target])
  else:
    subprocess.Popen(["xdg-open", target])


class LutConverterApp(tk.Tk):
  """Desktop GUI for batch converting and smoothing .xmp, .cube, and .3dl."""

  def __init__(self) -> None:
    super().__init__()
    self.title("3D LUT <-> Adobe XMP Converter & Smoother")
    self.geometry("1380x880")
    self.minsize(1100, 720)

    self.files: list[Path] = []
    self.smooth_files: list[Path] = []
    self._preview_src_img = None
    self._before_full_img = None
    self._after_full_img = None
    self._preview_lut_cache: tuple[Path, Lut3D] | None = None
    self._preview_after_id: str | None = None
    self._tk_before_img = None
    self._tk_after_img = None
    self._zoom_scale: float = 1.0
    self._zoom_fit: bool = True
    self._pan_x: float = 0.0
    self._pan_y: float = 0.0
    self._drag_start: tuple[int, int, float, float] | None = None
    self._build_ui()
    self._on_format_changed()

  def _build_ui(self) -> None:
    self.notebook = ttk.Notebook(self)
    self.notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

    self.tab_convert = ttk.Frame(self.notebook, padding=8)
    self.tab_smooth = ttk.Frame(self.notebook, padding=8)
    self.notebook.add(self.tab_convert, text="  Chuyển đổi định dạng  ")
    self.notebook.add(self.tab_smooth, text="  Làm mượt ma trận màu  ")

    self._build_convert_tab(self.tab_convert)
    self._build_smooth_tab(self.tab_smooth)

  # =====================================================================
  # TAB 1: Format Converter (existing feature, untouched)
  # =====================================================================
  def _build_convert_tab(self, parent: ttk.Frame) -> None:
    pad = {"padx": 8, "pady": 5}

    # --- 1. File list section ---
    file_frame = ttk.LabelFrame(
        parent, text="1. Danh sách file nguồn (.xmp, .cube, .3dl)"
    )
    file_frame.pack(fill=tk.BOTH, expand=True, **pad)

    btn_row = ttk.Frame(file_frame)
    btn_row.pack(fill=tk.X, padx=8, pady=(8, 4))
    ttk.Button(btn_row, text="+ Thêm File", command=self._add_files).pack(
        side=tk.LEFT, padx=(0, 6)
    )
    ttk.Button(btn_row, text="+ Thêm Thư mục", command=self._add_folder).pack(
        side=tk.LEFT, padx=(0, 6)
    )
    ttk.Button(
        btn_row, text="Xóa đã chọn", command=self._remove_selected
    ).pack(side=tk.LEFT, padx=(0, 6))
    ttk.Button(btn_row, text="Xóa tất cả", command=self._clear_files).pack(
        side=tk.LEFT
    )
    self.count_var = tk.StringVar(value="0 file")
    ttk.Label(btn_row, textvariable=self.count_var).pack(side=tk.RIGHT)

    list_wrap = ttk.Frame(file_frame)
    list_wrap.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
    self.listbox = tk.Listbox(list_wrap, selectmode=tk.EXTENDED, height=6)
    sb = ttk.Scrollbar(
        list_wrap, orient=tk.VERTICAL, command=self.listbox.yview
    )
    self.listbox.configure(yscrollcommand=sb.set)
    self.listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    sb.pack(side=tk.RIGHT, fill=tk.Y)

    # --- 2. Common Output Settings ---
    common_frame = ttk.LabelFrame(parent, text="2. Cấu hình đầu ra chung")
    common_frame.pack(fill=tk.X, **pad)

    row1 = ttk.Frame(common_frame)
    row1.pack(fill=tk.X, padx=8, pady=6)

    ttk.Label(row1, text="Định dạng đầu ra:").pack(side=tk.LEFT)
    self.target_fmt = tk.StringVar(value=".xmp")
    fmt_combo = ttk.Combobox(
        row1,
        textvariable=self.target_fmt,
        values=[".xmp", ".cube", ".3dl"],
        state="readonly",
        width=8,
    )
    fmt_combo.pack(side=tk.LEFT, padx=(6, 18))
    fmt_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_format_changed())

    ttk.Label(row1, text="Kích thước lưới (Grid):").pack(side=tk.LEFT)
    self.grid_size = tk.StringVar(value="Giữ nguyên (Original)")
    self.size_combo = ttk.Combobox(
        row1,
        textvariable=self.grid_size,
        values=[
            "Giữ nguyên (Original)",
            "11 (11x11x11 - Siêu nhẹ)",
            "17 (Nhẹ)",
            "32 (Adobe XMP chuẩn)",
            "33 (Resolve / Premiere)",
            "64 (Chi tiết cao)",
        ],
        state="readonly",
        width=26,
    )
    self.size_combo.pack(side=tk.LEFT, padx=(6, 12))

    self.grid_hint_var = tk.StringVar(value="")
    ttk.Label(
        row1, textvariable=self.grid_hint_var, foreground="#555555"
    ).pack(side=tk.LEFT)

    row2 = ttk.Frame(common_frame)
    row2.pack(fill=tk.X, padx=8, pady=(0, 6))
    ttk.Label(row2, text="Thư mục xuất:").pack(side=tk.LEFT)
    self.out_dir_var = tk.StringVar(value="")
    ttk.Entry(row2, textvariable=self.out_dir_var).pack(
        side=tk.LEFT, fill=tk.X, expand=True, padx=6
    )
    ttk.Button(row2, text="Chọn...", command=self._choose_out_dir).pack(
        side=tk.LEFT, padx=(0, 6)
    )
    ttk.Label(row2, text="(Để trống = cùng thư mục gốc)").pack(side=tk.LEFT)

    row3 = ttk.Frame(common_frame)
    row3.pack(fill=tk.X, padx=8, pady=(0, 6))
    self.open_folder_var = tk.BooleanVar(value=True)
    ttk.Checkbutton(
        row3,
        text="Tự động mở thư mục xuất sau khi chuyển đổi xong",
        variable=self.open_folder_var,
    ).pack(side=tk.LEFT)

    # --- 3. Format-specific Settings Container ---
    self.fmt_specific_container = ttk.Frame(parent)
    self.fmt_specific_container.pack(fill=tk.X, **pad)

    # 3a. XMP-only settings
    self.xmp_frame = ttk.LabelFrame(
        self.fmt_specific_container,
        text="3. Tùy chọn riêng cho Adobe XMP (.xmp)",
    )

    mrow1 = ttk.Frame(self.xmp_frame)
    mrow1.pack(fill=tk.X, padx=8, pady=(6, 4))
    ttk.Label(mrow1, text="Cluster (Nhóm):", width=14).pack(side=tk.LEFT)
    self.cluster_var = tk.StringVar(value="")
    ttk.Entry(mrow1, textvariable=self.cluster_var, width=24).pack(
        side=tk.LEFT, padx=(0, 14)
    )
    self.supports_amount_var = tk.BooleanVar(value=True)
    ttk.Checkbutton(
        mrow1,
        text="Hỗ trợ thanh trượt Amount (SupportsAmount)",
        variable=self.supports_amount_var,
    ).pack(side=tk.LEFT)

    mrow2 = ttk.Frame(self.xmp_frame)
    mrow2.pack(fill=tk.X, padx=8, pady=4)
    ttk.Label(mrow2, text="Copyright:", width=14).pack(side=tk.LEFT)
    self.copyright_var = tk.StringVar(value="")
    ttk.Entry(mrow2, textvariable=self.copyright_var).pack(
        side=tk.LEFT, fill=tk.X, expand=True
    )

    mrow3 = ttk.Frame(self.xmp_frame)
    mrow3.pack(fill=tk.X, padx=8, pady=(4, 8))
    ttk.Label(mrow3, text="ContactInfo:", width=14).pack(side=tk.LEFT)
    self.contact_var = tk.StringVar(value="")
    ttk.Entry(mrow3, textvariable=self.contact_var).pack(
        side=tk.LEFT, fill=tk.X, expand=True
    )

    # 3b. CUBE-only settings
    self.cube_frame = ttk.LabelFrame(
        self.fmt_specific_container,
        text="3. Tùy chọn riêng cho CUBE (.cube)",
    )
    crow1 = ttk.Frame(self.cube_frame)
    crow1.pack(fill=tk.X, padx=8, pady=8)
    ttk.Label(
        crow1,
        text=(
            "Hỗ trợ xuất .cube chuẩn 11x11x11 hoặc chuyển đổi / nâng cấp"
            " .cube 11x11x11 lên lưới cao hơn (17, 32, 33, 64)."
        ),
        foreground="#444444",
    ).pack(side=tk.LEFT)

    # 3c. 3DL-only settings
    self.dl3_frame = ttk.LabelFrame(
        self.fmt_specific_container,
        text="3. Tùy chọn riêng cho 3DL (.3dl)",
    )
    drow1 = ttk.Frame(self.dl3_frame)
    drow1.pack(fill=tk.X, padx=8, pady=8)
    ttk.Label(drow1, text="Độ sâu bit đầu ra (Bit depth):").pack(side=tk.LEFT)
    self.bit_depth = tk.StringVar(value="12")
    ttk.Combobox(
        drow1,
        textvariable=self.bit_depth,
        values=["10", "12", "16"],
        state="readonly",
        width=6,
    ).pack(side=tk.LEFT, padx=(6, 12))
    ttk.Label(
        drow1,
        text="(12-bit: chuẩn Autodesk/Lustre/Photoshop, 16-bit: chính xác tối đa)",
        foreground="#555555",
    ).pack(side=tk.LEFT)

    # --- 4. Action & Progress ---
    act_row = ttk.Frame(parent)
    act_row.pack(fill=tk.X, **pad)
    self.convert_btn = ttk.Button(
        act_row, text="Chuyển đổi ngay", command=self._start_convert
    )
    self.convert_btn.pack(side=tk.LEFT)
    self.progress = ttk.Progressbar(act_row, mode="determinate")
    self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10)

    # --- 5. Log ---
    log_frame = ttk.LabelFrame(parent, text="Nhật ký xử lý")
    log_frame.pack(fill=tk.BOTH, expand=True, **pad)
    self.log_text = tk.Text(log_frame, height=7, state=tk.DISABLED)
    self.log_text.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

  # =====================================================================
  # TAB 2: Dedicated Matrix Smoothing (same format as input) + Preview
  # =====================================================================
  def _build_smooth_tab(self, parent: ttk.Frame) -> None:
    pad = {"padx": 6, "pady": 4}

    paned = ttk.PanedWindow(parent, orient=tk.HORIZONTAL)
    paned.pack(fill=tk.BOTH, expand=True)

    left_col = ttk.Frame(paned)
    right_col = ttk.Frame(paned)
    paned.add(left_col, weight=2)
    paned.add(right_col, weight=5)

    # --- 1. File list ---
    s_file_frame = ttk.LabelFrame(
        left_col,
        text="1. Danh sách file cần làm mượt (.xmp, .cube, .3dl — giữ nguyên định dạng)",
    )
    s_file_frame.pack(fill=tk.BOTH, expand=True, **pad)

    s_btn_row = ttk.Frame(s_file_frame)
    s_btn_row.pack(fill=tk.X, padx=8, pady=(8, 4))
    ttk.Button(
        s_btn_row, text="+ Thêm File", command=self._smooth_add_files
    ).pack(side=tk.LEFT, padx=(0, 6))
    ttk.Button(
        s_btn_row, text="+ Thêm Thư mục", command=self._smooth_add_folder
    ).pack(side=tk.LEFT, padx=(0, 6))
    ttk.Button(
        s_btn_row, text="Xóa đã chọn", command=self._smooth_remove_selected
    ).pack(side=tk.LEFT, padx=(0, 6))
    ttk.Button(
        s_btn_row, text="Xóa tất cả", command=self._smooth_clear_files
    ).pack(side=tk.LEFT)
    self.smooth_count_var = tk.StringVar(value="0 file")
    ttk.Label(s_btn_row, textvariable=self.smooth_count_var).pack(
        side=tk.RIGHT
    )

    s_list_wrap = ttk.Frame(s_file_frame)
    s_list_wrap.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
    self.smooth_listbox = tk.Listbox(
        s_list_wrap, selectmode=tk.EXTENDED, height=5, exportselection=False
    )
    s_sb = ttk.Scrollbar(
        s_list_wrap, orient=tk.VERTICAL, command=self.smooth_listbox.yview
    )
    self.smooth_listbox.configure(yscrollcommand=s_sb.set)
    self.smooth_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    s_sb.pack(side=tk.RIGHT, fill=tk.Y)
    self.smooth_listbox.bind(
        "<<ListboxSelect>>", lambda _e: self._schedule_preview_update()
    )

    # --- 2. Smoothing parameters ---
    s_opt_frame = ttk.LabelFrame(
        left_col, text="2. Cấu hình làm mượt ma trận màu"
    )
    s_opt_frame.pack(fill=tk.X, **pad)

    sr1 = ttk.Frame(s_opt_frame)
    sr1.pack(fill=tk.X, padx=8, pady=(8, 4))
    ttk.Label(sr1, text="Cường độ làm mượt:").pack(side=tk.LEFT)
    self.smooth_strength_var = tk.DoubleVar(value=65.0)
    self.smooth_strength_label = ttk.Label(
        sr1, text="65% (Khuyên dùng)", width=20
    )
    scale = ttk.Scale(
        sr1,
        from_=0.0,
        to=100.0,
        orient=tk.HORIZONTAL,
        variable=self.smooth_strength_var,
        command=self._on_smooth_strength_changed,
    )
    scale.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(10, 10))
    self.smooth_strength_label.pack(side=tk.LEFT)

    sr2 = ttk.Frame(s_opt_frame)
    sr2.pack(fill=tk.X, padx=8, pady=4)
    self.smooth_protect_edges_var = tk.BooleanVar(value=True)
    ttk.Checkbutton(
        sr2,
        text="Bảo vệ 8 góc & biên khối màu (tránh ám màu trung tính)",
        variable=self.smooth_protect_edges_var,
        command=self._schedule_preview_update,
    ).pack(side=tk.LEFT)

    sr3 = ttk.Frame(s_opt_frame)
    sr3.pack(fill=tk.X, padx=8, pady=4)
    ttk.Label(sr3, text="Lưới đầu ra:").pack(side=tk.LEFT)
    self.smooth_grid_var = tk.StringVar(value="Giữ nguyên (Original)")
    s_grid_cb = ttk.Combobox(
        sr3,
        textvariable=self.smooth_grid_var,
        values=[
            "Giữ nguyên (Original)",
            "17 (Nhẹ)",
            "32 (Adobe XMP chuẩn)",
            "33 (Resolve / Premiere)",
            "64 (Chi tiết cao)",
        ],
        state="readonly",
        width=24,
    )
    s_grid_cb.pack(side=tk.LEFT, padx=(6, 8))
    s_grid_cb.bind(
        "<<ComboboxSelected>>", lambda _e: self._schedule_preview_update()
    )
    ttk.Label(
        sr3,
        text="(Tricubic Catmull-Rom)",
        foreground="#555555",
    ).pack(side=tk.LEFT)

    sr4 = ttk.Frame(s_opt_frame)
    sr4.pack(fill=tk.X, padx=8, pady=(4, 4))
    ttk.Label(sr4, text="Thư mục xuất:").pack(side=tk.LEFT)
    self.smooth_out_dir_var = tk.StringVar(value="")
    ttk.Entry(sr4, textvariable=self.smooth_out_dir_var).pack(
        side=tk.LEFT, fill=tk.X, expand=True, padx=6
    )
    ttk.Button(sr4, text="Chọn...", command=self._smooth_choose_out_dir).pack(
        side=tk.LEFT
    )

    sr5 = ttk.Frame(s_opt_frame)
    sr5.pack(fill=tk.X, padx=8, pady=(0, 8))
    self.smooth_open_folder_var = tk.BooleanVar(value=True)
    ttk.Checkbutton(
        sr5,
        text="Tự động mở thư mục xuất sau khi làm mượt xong",
        variable=self.smooth_open_folder_var,
    ).pack(side=tk.LEFT)

    # --- 3. Action & Progress ---
    s_act_row = ttk.Frame(left_col)
    s_act_row.pack(fill=tk.X, **pad)
    self.smooth_btn = ttk.Button(
        s_act_row, text="Làm mượt ngay", command=self._start_smooth
    )
    self.smooth_btn.pack(side=tk.LEFT)
    self.smooth_progress = ttk.Progressbar(s_act_row, mode="determinate")
    self.smooth_progress.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10)

    # --- 4. Log ---
    s_log_frame = ttk.LabelFrame(left_col, text="Nhật ký làm mượt")
    s_log_frame.pack(fill=tk.BOTH, expand=True, **pad)
    self.smooth_log_text = tk.Text(s_log_frame, height=6, state=tk.DISABLED)
    self.smooth_log_text.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

    # --- Right Column: Preview & Before/After Comparison ---
    prev_frame = ttk.LabelFrame(
        right_col, text="Xem trước & So sánh (Trước / Sau)"
    )
    prev_frame.pack(fill=tk.BOTH, expand=True, **pad)

    p_top = ttk.Frame(prev_frame)
    p_top.pack(fill=tk.X, padx=8, pady=(8, 4))
    ttk.Button(
        p_top, text="Chọn ảnh mẫu...", command=self._choose_preview_image
    ).pack(side=tk.LEFT, padx=(0, 6))
    ttk.Button(
        p_top, text="Ảnh test dải màu", command=self._use_test_gradient_image
    ).pack(side=tk.LEFT, padx=(0, 12))

    ttk.Button(
        p_top, text="−", width=3, command=lambda: self._step_zoom(1 / 1.25)
    ).pack(side=tk.LEFT, padx=(0, 2))
    self.zoom_label_var = tk.StringVar(value="Fit")
    ttk.Label(
        p_top, textvariable=self.zoom_label_var, width=7, anchor=tk.CENTER
    ).pack(side=tk.LEFT)
    ttk.Button(
        p_top, text="+", width=3, command=lambda: self._step_zoom(1.25)
    ).pack(side=tk.LEFT, padx=(2, 4))
    ttk.Button(p_top, text="Fit", width=4, command=self._reset_zoom_fit).pack(
        side=tk.LEFT, padx=(0, 2)
    )
    ttk.Button(
        p_top, text="100%", width=5, command=lambda: self._set_zoom(1.0)
    ).pack(side=tk.LEFT)

    p_mode = ttk.Frame(prev_frame)
    p_mode.pack(fill=tk.X, padx=8, pady=(0, 6))
    ttk.Label(p_mode, text="Khung trên:").pack(side=tk.LEFT)
    self.preview_compare_mode = tk.StringVar(value="lut_orig")
    ttk.Radiobutton(
        p_mode,
        text="LUT gốc",
        variable=self.preview_compare_mode,
        value="lut_orig",
        command=self._schedule_preview_update,
    ).pack(side=tk.LEFT, padx=(6, 6))
    ttk.Radiobutton(
        p_mode,
        text="Ảnh gốc (chưa LUT)",
        variable=self.preview_compare_mode,
        value="raw_orig",
        command=self._schedule_preview_update,
    ).pack(side=tk.LEFT, padx=(0, 12))
    ttk.Label(
        p_mode,
        text="(Lăn chuột: Zoom đồng bộ | Kéo chuột: Di chuyển | Nhấp đúp: Fit)",
        foreground="#666666",
    ).pack(side=tk.RIGHT)

    self.preview_info_var = tk.StringVar(
        value="Chọn ảnh mẫu & file LUT/XMP để xem trước"
    )
    ttk.Label(
        prev_frame,
        textvariable=self.preview_info_var,
        foreground="#555555",
    ).pack(fill=tk.X, padx=8, pady=(0, 4))

    self.before_title_var = tk.StringVar(value="Trước (LUT gốc)")
    ttk.Label(
        prev_frame,
        textvariable=self.before_title_var,
        font=("Segoe UI", 9, "bold"),
    ).pack(anchor=tk.W, padx=8)
    self.before_canvas = tk.Canvas(
        prev_frame, bg="#1e1e1e", highlightthickness=1, highlightbackground="#444"
    )
    self.before_canvas.pack(fill=tk.BOTH, expand=True, padx=8, pady=(2, 6))

    self.after_title_var = tk.StringVar(value="Sau khi làm mượt (65%)")
    ttk.Label(
        prev_frame,
        textvariable=self.after_title_var,
        font=("Segoe UI", 9, "bold"),
    ).pack(anchor=tk.W, padx=8)
    self.after_canvas = tk.Canvas(
        prev_frame, bg="#1e1e1e", highlightthickness=1, highlightbackground="#444"
    )
    self.after_canvas.pack(fill=tk.BOTH, expand=True, padx=8, pady=(2, 8))

    for cvs in (self.before_canvas, self.after_canvas):
      cvs.bind("<Configure>", lambda _e: self._render_preview_canvases())
      cvs.bind("<MouseWheel>", self._on_preview_wheel)
      cvs.bind("<Button-4>", lambda e: self._on_preview_wheel_linux(e, 1.25))
      cvs.bind("<Button-5>", lambda e: self._on_preview_wheel_linux(e, 1 / 1.25))
      cvs.bind("<ButtonPress-1>", self._on_preview_drag_start)
      cvs.bind("<B1-Motion>", self._on_preview_drag_move)
      cvs.bind("<Double-Button-1>", lambda _e: self._reset_zoom_fit())

  # =====================================================================
  # Tab 1 helpers & actions
  # =====================================================================
  def _on_format_changed(self) -> None:
    fmt = self.target_fmt.get()
    self.xmp_frame.pack_forget()
    self.cube_frame.pack_forget()
    self.dl3_frame.pack_forget()

    if fmt == ".xmp":
      self.xmp_frame.pack(fill=tk.X)
      self.grid_hint_var.set("Khuyên dùng: 32 cho Adobe Camera Raw")
    elif fmt == ".cube":
      self.cube_frame.pack(fill=tk.X)
      self.grid_hint_var.set("Hỗ trợ 11x11x11 hoặc nâng cấp 17 / 32 / 33 / 64")
    elif fmt == ".3dl":
      self.dl3_frame.pack(fill=tk.X)
      self.grid_hint_var.set("Khuyên dùng: Giữ nguyên hoặc 17 / 32 / 33")

  def _log(self, msg: str) -> None:
    self.log_text.configure(state=tk.NORMAL)
    self.log_text.insert(tk.END, msg + "\n")
    self.log_text.see(tk.END)
    self.log_text.configure(state=tk.DISABLED)

  def _refresh_list(self) -> None:
    self.listbox.delete(0, tk.END)
    for f in self.files:
      self.listbox.insert(tk.END, str(f))
    self.count_var.set(f"{len(self.files)} file")

  def _add_files(self) -> None:
    paths = filedialog.askopenfilenames(
        title="Chọn file LUT / XMP",
        filetypes=[
            ("Supported LUT/XMP", "*.xmp *.cube *.3dl"),
            ("Adobe XMP", "*.xmp"),
            ("CUBE LUT", "*.cube"),
            ("3DL LUT", "*.3dl"),
        ],
    )
    existing = set(self.files)
    for p in paths:
      path = Path(p)
      if path not in existing:
        self.files.append(path)
        existing.add(path)
    self._refresh_list()

  def _add_folder(self) -> None:
    folder = filedialog.askdirectory(title="Chọn thư mục chứa file LUT / XMP")
    if not folder:
      return
    existing = set(self.files)
    for path in sorted(Path(folder).iterdir()):
      if path.is_file() and path.suffix.lower() in SUPPORTED_EXTS:
        if path not in existing:
          self.files.append(path)
          existing.add(path)
    self._refresh_list()

  def _remove_selected(self) -> None:
    sel = set(self.listbox.curselection())
    self.files = [f for i, f in enumerate(self.files) if i not in sel]
    self._refresh_list()

  def _clear_files(self) -> None:
    self.files.clear()
    self._refresh_list()

  def _choose_out_dir(self) -> None:
    folder = filedialog.askdirectory(title="Chọn thư mục xuất file")
    if folder:
      self.out_dir_var.set(folder)

  @staticmethod
  def _parse_grid_choice(val: str) -> int | None:
    if val.startswith("Giữ nguyên"):
      return None
    return int(val.split()[0])

  def _start_convert(self) -> None:
    if not self.files:
      messagebox.showwarning(
          "Chưa có file", "Vui lòng thêm ít nhất 1 file để chuyển đổi."
      )
      return

    self.convert_btn.configure(state=tk.DISABLED)
    self.progress.configure(maximum=len(self.files), value=0)
    self._log(
        f"--- Bắt đầu chuyển đổi {len(self.files)} file sang"
        f" {self.target_fmt.get()} ---"
    )

    args = {
        "files": list(self.files),
        "target_ext": self.target_fmt.get(),
        "target_size": self._parse_grid_choice(self.grid_size.get()),
        "bit_depth": int(self.bit_depth.get()),
        "out_dir": self.out_dir_var.get().strip(),
        "cluster": self.cluster_var.get().strip(),
        "copyright": self.copyright_var.get().strip(),
        "contact": self.contact_var.get().strip(),
        "supports_amount": self.supports_amount_var.get(),
        "open_folder": self.open_folder_var.get(),
    }
    threading.Thread(
        target=self._run_worker, args=(args,), daemon=True
    ).start()

  def _run_worker(self, args: dict) -> None:
    ok_count = 0
    err_count = 0
    output_dirs: list[Path] = []
    seen_dirs: set[Path] = set()

    for idx, src in enumerate(args["files"], start=1):
      out_dir = Path(args["out_dir"]) if args["out_dir"] else src.parent
      dst = out_dir / f"{src.stem}{args['target_ext']}"
      if dst.resolve() == src.resolve():
        ts = args["target_size"]
        suffix = f"_{ts}x{ts}x{ts}" if ts else "_converted"
        dst = out_dir / f"{src.stem}{suffix}{args['target_ext']}"
      try:
        info = convert_file(
            src,
            dst,
            target_size=args["target_size"],
            bit_depth_3dl=args["bit_depth"],
            cluster=args["cluster"],
            copyright_text=args["copyright"],
            contact_info=args["contact"],
            supports_amount=args["supports_amount"],
        )
        ok_count += 1
        resolved_dir = dst.parent.resolve()
        if resolved_dir not in seen_dirs:
          seen_dirs.add(resolved_dir)
          output_dirs.append(resolved_dir)

        extra = f" | MD5={info['rgb_table']}" if "rgb_table" in info else ""
        msg = (
            f"[OK] {src.name} -> {dst.name} "
            f"(Grid {info['orig_size']} -> {info['out_size']}{extra})"
        )
      except Exception as exc:
        err_count += 1
        msg = f"[ERR] {src.name}: {exc}"

      self.after(0, self._on_item_done, idx, msg)

    self.after(
        0,
        self._on_all_done,
        ok_count,
        err_count,
        output_dirs,
        args["open_folder"],
    )

  def _on_item_done(self, idx: int, msg: str) -> None:
    self.progress.configure(value=idx)
    self._log(msg)

  def _on_all_done(
      self,
      ok_count: int,
      err_count: int,
      output_dirs: list[Path],
      open_folder: bool,
  ) -> None:
    self.convert_btn.configure(state=tk.NORMAL)
    self._log(f"--- Hoàn tất: {ok_count} thành công, {err_count} lỗi ---")
    if open_folder and ok_count > 0 and output_dirs:
      try:
        open_folder_in_explorer(output_dirs[0])
      except Exception as exc:
        self._log(f"[WARN] Không thể mở thư mục xuất: {exc}")
    messagebox.showinfo(
        "Hoàn tất",
        f"Đã chuyển đổi xong!\nThành công: {ok_count}\nLỗi: {err_count}",
    )

  # =====================================================================
  # Tab 2 helpers & actions (Matrix Smoothing)
  # =====================================================================
  def _on_smooth_strength_changed(self, _val: str) -> None:
    pct = int(round(self.smooth_strength_var.get()))
    if pct == 100:
      desc = "100% (Giữ nguyên)"
    elif pct >= 75:
      desc = f"{pct}% (Mượt nhẹ)"
    elif pct >= 50:
      desc = f"{pct}% (Khuyên dùng)"
    elif pct >= 25:
      desc = f"{pct}% (Làm phẳng vừa)"
    else:
      desc = f"{pct}% (Làm phẳng mạnh)"
    self.smooth_strength_label.configure(text=desc)
    self._schedule_preview_update()

  def _smooth_log(self, msg: str) -> None:
    self.smooth_log_text.configure(state=tk.NORMAL)
    self.smooth_log_text.insert(tk.END, msg + "\n")
    self.smooth_log_text.see(tk.END)
    self.smooth_log_text.configure(state=tk.DISABLED)

  def _smooth_refresh_list(self) -> None:
    self.smooth_listbox.delete(0, tk.END)
    for f in self.smooth_files:
      self.smooth_listbox.insert(tk.END, str(f))
    self.smooth_count_var.set(f"{len(self.smooth_files)} file")
    if self.smooth_files and not self.smooth_listbox.curselection():
      self.smooth_listbox.selection_set(0)
    self._schedule_preview_update()

  def _choose_preview_image(self) -> None:
    path = filedialog.askopenfilename(
        title="Chọn ảnh mẫu để xem trước LUT",
        filetypes=[
            ("Image files", "*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff"),
            ("All files", "*.*"),
        ],
    )
    if not path:
      return
    from PIL import Image

    img = Image.open(path).convert("RGB")
    img.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
    self._preview_src_img = img
    self._reset_zoom_fit(render=False)
    self._schedule_preview_update()

  def _use_test_gradient_image(self) -> None:
    import numpy as np
    from PIL import Image

    w, h = 900, 450
    x = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    arr = np.zeros((h, w, 3), dtype=np.float32)

    b_h = h // 5
    arr[0:b_h, :, :] = x[..., None]
    arr[b_h : 2 * b_h, :, 0] = np.clip(0.15 + 0.85 * x, 0, 1)
    arr[b_h : 2 * b_h, :, 1] = np.clip(0.08 + 0.70 * x, 0, 1)
    arr[b_h : 2 * b_h, :, 2] = np.clip(0.05 + 0.58 * x, 0, 1)
    arr[2 * b_h : 3 * b_h, :, 0] = x
    arr[2 * b_h : 3 * b_h, :, 1] = 0.25 * (1.0 - x)
    arr[2 * b_h : 3 * b_h, :, 2] = 0.25 * (1.0 - x)
    arr[3 * b_h : 4 * b_h, :, 1] = x
    arr[3 * b_h : 4 * b_h, :, 0] = 0.2 * (1.0 - x)
    arr[3 * b_h : 4 * b_h, :, 2] = 0.2 * (1.0 - x)
    arr[4 * b_h :, :, 2] = np.clip(0.2 + 0.8 * x, 0, 1)
    arr[4 * b_h :, :, 1] = np.clip(0.1 + 0.65 * x, 0, 1)
    arr[4 * b_h :, :, 0] = np.clip(0.05 + 0.45 * x, 0, 1)

    self._preview_src_img = Image.fromarray(
        np.round(arr * 255).astype(np.uint8), mode="RGB"
    )
    self._reset_zoom_fit(render=False)
    self._schedule_preview_update()

  def _get_selected_smooth_file(self) -> Path | None:
    if not self.smooth_files:
      return None
    sel = self.smooth_listbox.curselection()
    idx = sel[0] if sel else 0
    if 0 <= idx < len(self.smooth_files):
      return self.smooth_files[idx]
    return self.smooth_files[0]

  def _schedule_preview_update(self) -> None:
    if self._preview_after_id is not None:
      self.after_cancel(self._preview_after_id)
    self._preview_after_id = self.after(140, self._update_preview)

  def _update_preview(self) -> None:
    self._preview_after_id = None
    if self._preview_src_img is None:
      return

    src_img = self._preview_src_img
    lut_path = self._get_selected_smooth_file()
    pct = int(round(self.smooth_strength_var.get()))

    if lut_path is None:
      self.preview_info_var.set("Đã nạp ảnh mẫu — hãy thêm/chọn 1 file LUT/XMP")
      self.before_title_var.set("Ảnh gốc (chưa có LUT)")
      self.after_title_var.set("Sau khi làm mượt (chưa chọn LUT)")
      self._before_full_img = src_img
      self._after_full_img = src_img
      self._render_preview_canvases()
      return

    try:
      if (
          self._preview_lut_cache is not None
          and self._preview_lut_cache[0] == lut_path
      ):
        orig_lut = self._preview_lut_cache[1]
      else:
        orig_lut, _ = load_lut(lut_path)
        self._preview_lut_cache = (lut_path, orig_lut)

      target_size = self._parse_grid_choice(self.smooth_grid_var.get())
      work_lut = (
          resample_lut_tricubic(orig_lut, target_size)
          if target_size is not None and target_size != orig_lut.size
          else orig_lut
      )
      smoothed_lut = smooth_lut(
          work_lut,
          strength=(100.0 - pct) / 100.0,
          protect_edges=self.smooth_protect_edges_var.get(),
      )

      if self.preview_compare_mode.get() == "raw_orig":
        self._before_full_img = src_img
        self.before_title_var.set("Ảnh gốc (chưa áp LUT)")
      else:
        self._before_full_img = apply_lut_to_image(src_img, orig_lut)
        self.before_title_var.set(f"Trước: {lut_path.name} (LUT gốc)")

      self._after_full_img = apply_lut_to_image(src_img, smoothed_lut)
      self.after_title_var.set(
          f"Sau làm mượt ({pct}%, lưới {smoothed_lut.size}x{smoothed_lut.size}x{smoothed_lut.size})"
      )
      self.preview_info_var.set(
          f"Đang xem trước: {lut_path.name} (gốc {orig_lut.size} -> {smoothed_lut.size})"
      )
      self._render_preview_canvases()
    except Exception as exc:
      self.preview_info_var.set(f"Lỗi xem trước: {exc}")

  def _effective_zoom(self, img_w: int, img_h: int, cw: int, ch: int) -> float:
    if self._zoom_fit:
      return max(0.05, min(cw / max(1, img_w), ch / max(1, img_h)))
    return self._zoom_scale

  def _reset_zoom_fit(self, render: bool = True) -> None:
    self._zoom_fit = True
    self._pan_x = 0.0
    self._pan_y = 0.0
    self.zoom_label_var.set("Fit")
    if render:
      self._render_preview_canvases()

  def _set_zoom(self, scale: float) -> None:
    self._zoom_fit = False
    self._zoom_scale = max(0.15, min(8.0, scale))
    self.zoom_label_var.set(f"{int(round(self._zoom_scale * 100))}%")
    self._render_preview_canvases()

  def _step_zoom(self, factor: float) -> None:
    if self._before_full_img is None:
      return
    cw = max(1, self.before_canvas.winfo_width())
    ch = max(1, self.before_canvas.winfo_height())
    iw, ih = self._before_full_img.size
    cur = self._effective_zoom(iw, ih, cw, ch)
    self._set_zoom(cur * factor)

  def _on_preview_wheel(self, event: tk.Event) -> None:
    if event.delta == 0:
      return
    factor = 1.15 if event.delta > 0 else (1.0 / 1.15)
    self._step_zoom(factor)

  def _on_preview_wheel_linux(self, _event: tk.Event, factor: float) -> None:
    self._step_zoom(factor)

  def _on_preview_drag_start(self, event: tk.Event) -> None:
    self._drag_start = (event.x, event.y, self._pan_x, self._pan_y)

  def _on_preview_drag_move(self, event: tk.Event) -> None:
    if self._drag_start is None or self._before_full_img is None:
      return
    sx, sy, px0, py0 = self._drag_start
    cw = max(1, self.before_canvas.winfo_width())
    ch = max(1, self.before_canvas.winfo_height())
    iw, ih = self._before_full_img.size
    scale = self._effective_zoom(iw, ih, cw, ch)
    self._pan_x = px0 - (event.x - sx) / scale
    self._pan_y = py0 - (event.y - sy) / scale
    self._render_preview_canvases()

  def _render_single_canvas(self, canvas: tk.Canvas, img) -> object | None:
    from PIL import Image, ImageTk

    cw = canvas.winfo_width()
    ch = canvas.winfo_height()
    if cw <= 1 or ch <= 1:
      cw, ch = 560, 280
    iw, ih = img.size
    scale = self._effective_zoom(iw, ih, cw, ch)

    # Clamp pan so image remains centered/bounded
    max_px = max(0.0, (iw - cw / scale) / 2.0)
    max_py = max(0.0, (ih - ch / scale) / 2.0)
    self._pan_x = max(-max_px, min(max_px, self._pan_x))
    self._pan_y = max(-max_py, min(max_py, self._pan_y))

    cx = iw / 2.0 + self._pan_x
    cy = ih / 2.0 + self._pan_y
    half_vw = (cw / scale) / 2.0
    half_vh = (ch / scale) / 2.0

    x0 = max(0.0, cx - half_vw)
    y0 = max(0.0, cy - half_vh)
    x1 = min(float(iw), cx + half_vw)
    y1 = min(float(ih), cy + half_vh)

    if x1 <= x0 or y1 <= y0:
      return None

    crop = img.crop((x0, y0, x1, y1))
    disp_w = max(1, int(round((x1 - x0) * scale)))
    disp_h = max(1, int(round((y1 - y0) * scale)))
    resample = (
        Image.Resampling.NEAREST if scale >= 2.0 else Image.Resampling.BILINEAR
    )
    resized = crop.resize((disp_w, disp_h), resample)
    tk_img = ImageTk.PhotoImage(resized)

    canvas.delete("all")
    canvas.create_image(cw // 2, ch // 2, image=tk_img, anchor=tk.CENTER)
    return tk_img

  def _render_preview_canvases(self) -> None:
    if self._before_full_img is None or self._after_full_img is None:
      return
    self._tk_before_img = self._render_single_canvas(
        self.before_canvas, self._before_full_img
    )
    self._tk_after_img = self._render_single_canvas(
        self.after_canvas, self._after_full_img
    )

  def _smooth_add_files(self) -> None:
    paths = filedialog.askopenfilenames(
        title="Chọn file LUT / XMP cần làm mượt",
        filetypes=[
            ("Supported LUT/XMP", "*.xmp *.cube *.3dl"),
            ("Adobe XMP", "*.xmp"),
            ("CUBE LUT", "*.cube"),
            ("3DL LUT", "*.3dl"),
        ],
    )
    existing = set(self.smooth_files)
    for p in paths:
      path = Path(p)
      if path not in existing:
        self.smooth_files.append(path)
        existing.add(path)
    self._smooth_refresh_list()

  def _smooth_add_folder(self) -> None:
    folder = filedialog.askdirectory(title="Chọn thư mục chứa file LUT / XMP")
    if not folder:
      return
    existing = set(self.smooth_files)
    for path in sorted(Path(folder).iterdir()):
      if path.is_file() and path.suffix.lower() in SUPPORTED_EXTS:
        if path not in existing:
          self.smooth_files.append(path)
          existing.add(path)
    self._smooth_refresh_list()

  def _smooth_remove_selected(self) -> None:
    sel = set(self.smooth_listbox.curselection())
    self.smooth_files = [
        f for i, f in enumerate(self.smooth_files) if i not in sel
    ]
    self._smooth_refresh_list()

  def _smooth_clear_files(self) -> None:
    self.smooth_files.clear()
    self._smooth_refresh_list()

  def _smooth_choose_out_dir(self) -> None:
    folder = filedialog.askdirectory(title="Chọn thư mục xuất file đã làm mượt")
    if folder:
      self.smooth_out_dir_var.set(folder)

  def _start_smooth(self) -> None:
    if not self.smooth_files:
      messagebox.showwarning(
          "Chưa có file", "Vui lòng thêm ít nhất 1 file để làm mượt."
      )
      return

    self.smooth_btn.configure(state=tk.DISABLED)
    self.smooth_progress.configure(maximum=len(self.smooth_files), value=0)
    pct = int(round(self.smooth_strength_var.get()))
    strength = (100.0 - pct) / 100.0
    self._smooth_log(
        f"--- Bắt đầu làm mượt {len(self.smooth_files)} file (Mức {pct}%) ---"
    )

    args = {
        "files": list(self.smooth_files),
        "strength": strength,
        "protect_edges": self.smooth_protect_edges_var.get(),
        "target_size": self._parse_grid_choice(self.smooth_grid_var.get()),
        "out_dir": self.smooth_out_dir_var.get().strip(),
        "open_folder": self.smooth_open_folder_var.get(),
    }
    threading.Thread(
        target=self._run_smooth_worker, args=(args,), daemon=True
    ).start()

  def _run_smooth_worker(self, args: dict) -> None:
    ok_count = 0
    err_count = 0
    output_dirs: list[Path] = []
    seen_dirs: set[Path] = set()

    for idx, src in enumerate(args["files"], start=1):
      out_dir = Path(args["out_dir"]) if args["out_dir"] else src.parent
      dst = out_dir / src.name
      if dst.resolve() == src.resolve():
        dst = out_dir / f"{src.stem}_smooth{src.suffix}"
      try:
        info = smooth_file(
            src,
            dst,
            strength=args["strength"],
            protect_edges=args["protect_edges"],
            target_size=args["target_size"],
            use_tricubic=True,
        )
        ok_count += 1
        resolved_dir = dst.parent.resolve()
        if resolved_dir not in seen_dirs:
          seen_dirs.add(resolved_dir)
          output_dirs.append(resolved_dir)
        msg = (
            f"[OK] {src.name} -> {dst.name} "
            f"(Grid {info['orig_size']} -> {info['out_size']})"
        )
      except Exception as exc:
        err_count += 1
        msg = f"[ERR] {src.name}: {exc}"

      self.after(0, self._on_smooth_item_done, idx, msg)

    self.after(
        0,
        self._on_smooth_all_done,
        ok_count,
        err_count,
        output_dirs,
        args["open_folder"],
    )

  def _on_smooth_item_done(self, idx: int, msg: str) -> None:
    self.smooth_progress.configure(value=idx)
    self._smooth_log(msg)

  def _on_smooth_all_done(
      self,
      ok_count: int,
      err_count: int,
      output_dirs: list[Path],
      open_folder: bool,
  ) -> None:
    self.smooth_btn.configure(state=tk.NORMAL)
    self._smooth_log(
        f"--- Hoàn tất làm mượt: {ok_count} thành công, {err_count} lỗi ---"
    )
    if open_folder and ok_count > 0 and output_dirs:
      try:
        open_folder_in_explorer(output_dirs[0])
      except Exception as exc:
        self._smooth_log(f"[WARN] Không thể mở thư mục xuất: {exc}")
    messagebox.showinfo(
        "Hoàn tất",
        f"Đã làm mượt xong!\nThành công: {ok_count}\nLỗi: {err_count}",
    )


def run_cli(argv: list[str]) -> int:
  parser = argparse.ArgumentParser(
      description=(
          "Convert and smooth Adobe Camera Raw .xmp, .cube, and .3dl 3D LUTs."
      )
  )
  sub = parser.add_subparsers(dest="cmd", required=True)

  p_conv = sub.add_parser("convert", help="Convert LUT/XMP files")
  p_conv.add_argument(
      "inputs", nargs="+", help="Input file(s) (.xmp, .cube, .3dl)"
  )
  p_conv.add_argument(
      "--to", required=True, choices=["xmp", "cube", "3dl"], help="Target format"
  )
  p_conv.add_argument("-o", "--out-dir", default="", help="Output directory")
  p_conv.add_argument(
      "--size",
      type=int,
      default=None,
      help="Resample LUT grid size (e.g. 32 or 33)",
  )
  p_conv.add_argument(
      "--bit-depth",
      type=int,
      default=12,
      choices=[10, 12, 16],
      help="Bit depth for .3dl",
  )
  p_conv.add_argument("--cluster", default="", help="XMP Cluster name")
  p_conv.add_argument("--copyright", default="", help="XMP Copyright")
  p_conv.add_argument("--contact", default="", help="XMP ContactInfo")

  p_smooth = sub.add_parser(
      "smooth", help="Smooth LUT/XMP files (output matches input format)"
  )
  p_smooth.add_argument(
      "inputs", nargs="+", help="Input file(s) (.xmp, .cube, .3dl)"
  )
  p_smooth.add_argument("-o", "--out-dir", default="", help="Output directory")
  p_smooth.add_argument(
      "--strength",
      type=float,
      default=0.35,
      help="Smoothing strength 0.0 - 1.0 (default 0.35)",
  )
  p_smooth.add_argument(
      "--size",
      type=int,
      default=None,
      help="Optional target grid size using Tricubic interpolation",
  )
  p_smooth.add_argument(
      "--no-protect-edges",
      action="store_true",
      help="Disable corner/edge protection",
  )

  p_info = sub.add_parser("info", help="Inspect .xmp, .cube, or .3dl file")
  p_info.add_argument("input", help="Input file")

  ns = parser.parse_args(argv)
  if ns.cmd == "info":
    lut, meta = load_lut(ns.input)
    print(f"File: {ns.input}")
    print(f"Title: {lut.title}")
    print(
        f"Grid Size: {lut.size}x{lut.size}x{lut.size} ({len(lut.data)} entries)"
    )
    print(f"Black (0,0,0) -> {tuple(round(x, 4) for x in lut.data[0])}")
    print(f"White (1,1,1) -> {tuple(round(x, 4) for x in lut.data[-1])}")
    if meta:
      for k in (
          "PresetType",
          "UUID",
          "Cluster",
          "Copyright",
          "ContactInfo",
          "RGBTable",
      ):
        if k in meta:
          print(f"  crs:{k} = {meta[k]}")
    return 0

  if ns.cmd == "smooth":
    for raw_in in ns.inputs:
      src = Path(raw_in)
      out_dir = Path(ns.out_dir) if ns.out_dir else src.parent
      dst = out_dir / src.name
      if dst.resolve() == src.resolve():
        dst = out_dir / f"{src.stem}_smooth{src.suffix}"
      info = smooth_file(
          src,
          dst,
          strength=ns.strength,
          protect_edges=not ns.no_protect_edges,
          target_size=ns.size,
          use_tricubic=True,
      )
      print(
          f"Smoothed: {info['src']} -> {info['dst']} (grid {info['orig_size']}"
          f" -> {info['out_size']})"
      )
    return 0

  target_ext = f".{ns.to}"
  for raw_in in ns.inputs:
    src = Path(raw_in)
    out_dir = Path(ns.out_dir) if ns.out_dir else src.parent
    dst = out_dir / f"{src.stem}{target_ext}"
    if dst.resolve() == src.resolve():
      suffix = f"_{ns.size}x{ns.size}x{ns.size}" if ns.size else "_converted"
      dst = out_dir / f"{src.stem}{suffix}{target_ext}"
    info = convert_file(
        src,
        dst,
        target_size=ns.size,
        bit_depth_3dl=ns.bit_depth,
        cluster=ns.cluster,
        copyright_text=ns.copyright,
        contact_info=ns.contact,
    )
    print(
        f"Converted: {info['src']} -> {info['dst']} (grid {info['orig_size']}"
        f" -> {info['out_size']})"
    )
  return 0


if __name__ == "__main__":
  if len(sys.argv) > 1:
    sys.exit(run_cli(sys.argv[1:]))
  app = LutConverterApp()
  app.mainloop()
