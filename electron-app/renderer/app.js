/* eslint-env browser */
'use strict';

/* ================= Tiện ích chung ================= */
const bridgeApi = window.api;
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const LUT_EXTS = ['.xmp', '.cube', '.3dl'];
const extOf = (p) => (p.match(/\.[^.\\/]+$/) || [''])[0].toLowerCase();
const baseOf = (p) => p.split(/[\\/]/).pop();

const esc = (s) => String(s ?? '')
  .replace(/&/g, '&amp;').replace(/</g, '&lt;')
  .replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function logLine(el, text, cls = '') {
  const div = document.createElement('div');
  if (cls) div.className = cls;
  div.textContent = text;
  el.appendChild(div);
  el.scrollTop = el.scrollHeight;
}

function clearLog(el) { el.innerHTML = ''; }

function fmtSize(size) {
  return size ? `${size}³` : '—';
}

/* ================= Thẻ (tab) ================= */
const tabs = [
  { btn: $('#tab-btn-convert'), pane: $('#tab-convert') },
  { btn: $('#tab-btn-smooth'), pane: $('#tab-smooth') },
];
tabs.forEach(({ btn, pane }) => {
  btn.addEventListener('click', () => {
    tabs.forEach((t) => {
      const on = t.btn === btn;
      t.btn.classList.toggle('active', on);
      t.btn.setAttribute('aria-selected', on ? 'true' : 'false');
      t.pane.classList.toggle('active', on);
      t.pane.hidden = !on;
    });
  });
});

/* =========================================================
   THẺ 1 — CHUYỂN ĐỔI (CONVERT)
   ========================================================= */

const fileListEl = $('#file-list');
const dropZone = $('#drop-zone');
const dropHint = $('#drop-hint');
const fileSummary = $('#file-summary');
const btnConvert = $('#btn-convert');
const convertLog = $('#convert-log');
const outDirInput = $('#out-dir');
const gridSelect = $('#grid-size');
const gridHint = $('#grid-hint');
const autoOpen = $('#auto-open');

let convertFiles = [];
let outExt = 'xmp';

const GRID_HINTS = {
  xmp: 'Khuyên dùng: 32 cho Adobe Camera Raw',
  cube: 'Giữ nguyên, hoặc 11 / 17 / 32 / 33 / 64 để nâng cấp',
  '3dl': 'Giữ nguyên, hoặc 17 / 32 / 33 (tối đa 12-bit)',
};

function setOutExt(ext) {
  outExt = ext;
  $$('#outfmt-seg .seg').forEach((seg) => {
    const on = seg.dataset.ext === ext;
    seg.classList.toggle('active', on);
    seg.setAttribute('aria-checked', on ? 'true' : 'false');
  });
  $('#fmt-xmp').hidden = ext !== 'xmp';
  $('#fmt-cube').hidden = ext !== 'cube';
  $('#fmt-3dl').hidden = ext !== '3dl';
  gridHint.textContent = GRID_HINTS[ext];
}

$$('#outfmt-seg .seg').forEach((seg) => {
  seg.addEventListener('click', () => setOutExt(seg.dataset.ext));
});

function renderFiles() {
  fileListEl.innerHTML = '';
  convertFiles.forEach((p, i) => {
    const ext = extOf(p);
    const chipCls = ext === '.xmp' ? 'xmp' : ext === '.cube' ? 'cube' : 'd3dl';
    const chipTxt = ext === '.3dl' ? '3DL' : ext.slice(1).toUpperCase();
    const row = document.createElement('li');
    row.innerHTML =
      `<span class="file-ext ${chipCls}">${chipTxt}</span>` +
      `<span class="file-name" title="${esc(p)}">${esc(baseOf(p))}</span>` +
      `<span class="file-meta"></span>` +
      `<button class="file-remove" data-remove="${i}" title="Xóa khỏi danh sách" aria-label="Xóa">✕</button>`;
    fileListEl.appendChild(row);
  });
  dropZone.classList.toggle('has-files', convertFiles.length > 0);
  fileSummary.textContent = convertFiles.length
    ? `Đã chọn ${convertFiles.length} tệp LUT`
    : 'Chưa có tệp nào';
  btnConvert.disabled = convertFiles.length === 0;
}

function onRemoveClick(e) {
  const btn = e.target.closest('[data-remove]');
  if (!btn) return;
  convertFiles.splice(Number(btn.dataset.remove), 1);
  renderFiles();
}
fileListEl.addEventListener('click', onRemoveClick);

function addPaths(paths) {
  let added = 0;
  const set = new Set(convertFiles.map((p) => p.toLowerCase()));
  for (const p of paths) {
    if (!LUT_EXTS.includes(extOf(p))) continue;
    const key = p.toLowerCase();
    if (set.has(key)) continue;
    set.add(key);
    convertFiles.push(p);
    added++;
  }
  if (added) renderFiles();
  return added;
}

$('#btn-add-files').addEventListener('click', async () => {
  addPaths(await bridgeApi.pickFiles());
});

$('#btn-add-folder').addEventListener('click', async () => {
  const dir = (await bridgeApi.pickFolder())[0];
  if (!dir) return;
  const files = await bridgeApi.scanFolder(dir);
  const added = addPaths(files);
  logLine(convertLog, added
    ? `Đã quét thư mục: thêm ${added} tệp LUT.`
    : 'Thư mục không chứa tệp LUT nào.', 'muted');
  convertLog.scrollTop = convertLog.scrollHeight;
});

$('#btn-clear-files').addEventListener('click', () => {
  convertFiles = [];
  renderFiles();
});

/* Kéo–thả tệp */
['dragenter', 'dragover'].forEach((ev) => {
  dropZone.addEventListener(ev, (e) => {
    e.preventDefault();
    dropZone.classList.add('dragover');
  });
});
['dragleave', 'drop'].forEach((ev) => {
  dropZone.addEventListener(ev, (e) => {
    e.preventDefault();
    dropZone.classList.remove('dragover');
  });
});
dropZone.addEventListener('drop', (e) => {
  const paths = Array.from(e.dataTransfer.files || [])
    .map((f) => bridgeApi.getPathForFile(f))
    .filter(Boolean);
  addPaths(paths);
});
// Ngăn cửa sổ mở tệp khi thả ra ngoài vùng drop
window.addEventListener('dragover', (e) => e.preventDefault());
window.addEventListener('drop', (e) => e.preventDefault());

$('#btn-out-dir').addEventListener('click', async () => {
  const dir = await bridgeApi.pickOutputDir();
  if (dir) outDirInput.value = dir;
});

function readGridValue(sel) {
  const v = sel.value;
  return v ? Number(v) : null;
}

async function runConvert() {
  if (!convertFiles.length || btnConvert.disabled) return;
  btnConvert.disabled = true;
  clearLog(convertLog);
  logLine(convertLog, `Đang chuyển đổi ${convertFiles.length} tệp sang .${outExt}…`, 'muted');

  const targetSize = readGridValue(gridSelect);
  const options = {
    target_ext: '.' + outExt,
    target_size: targetSize,
    bit_depth_3dl: outExt === '3dl' ? Number($('#dl3-bitdepth').value) : 12,
    cluster: $('#xmp-cluster').value.trim(),
    copyright: $('#xmp-copyright').value.trim(),
    contact: $('#xmp-contact').value.trim(),
    supports_amount: $('#xmp-supports-amount').checked,
    out_dir: outDirInput.value.trim() || null,
  };

  const t0 = performance.now();
  try {
    const res = await bridgeApi.run({ cmd: 'convert_batch', files: convertFiles, options });
    const dt = ((performance.now() - t0) / 1000).toFixed(1);
    if (!res.ok) {
      logLine(convertLog, `✖ Lỗi: ${res.error}`, 'err');
      if (res.trace) logLine(convertLog, res.trace.split('\n').slice(-3).join('\n'), 'err muted');
    } else {
      for (const r of res.results) {
        let line = `✔ ${baseOf(r.src)} → ${baseOf(r.dst)}` +
          (r.orig_size && r.out_size && r.orig_size !== r.out_size
            ? ` (${fmtSize(r.orig_size)} → ${fmtSize(r.out_size)})` : '');
        if (r.rgb_table) line += ` | MD5=${r.rgb_table}`;
        logLine(convertLog, line, 'ok');
      }
      for (const er of res.errors) {
        logLine(convertLog, `✖ ${baseOf(er.src)}: ${er.error}`, 'err');
      }
      const okN = res.results.length;
      const errN = res.errors.length;
      logLine(convertLog,
        `Hoàn tất: ${okN} tệp thành công${errN ? `, ${errN} lỗi` : ''} trong ${dt}s.`,
        errN ? '' : 'ok');
      if (autoOpen.checked && res.results.length) {
        await bridgeApi.showInFolder(res.results[res.results.length - 1].dst);
      }
    }
  } catch (err) {
    logLine(convertLog, `✖ ${err.message}`, 'err');
  } finally {
    btnConvert.disabled = convertFiles.length === 0;
  }
}

btnConvert.addEventListener('click', runConvert);

/* =========================================================
   THẺ 2 — LÀM MƯỢT (SMOOTH)
   ========================================================= */

const smoothLutInput = $('#smooth-lut');
const smoothLutInfo = $('#smooth-lut-info');
const smoothImageInput = $('#smooth-image');
const strengthSlider = $('#strength');
const strengthPct = $('#strength-pct');
const strengthDesc = $('#strength-desc');
const smoothSizeSelect = $('#smooth-size');
const smoothOutDirInput = $('#smooth-out-dir');
const btnSmooth = $('#btn-smooth');
const smoothLog = $('#smooth-log');

const strengthDescFor = (pct) => {
  if (pct >= 100) return 'Giữ nguyên';
  if (pct >= 75) return 'Mượt nhẹ';
  if (pct >= 50) return 'Khuyên dùng';
  if (pct >= 25) return 'Làm phẳng vừa';
  return 'Làm phẳng mạnh';
};

function refreshStrengthLabel() {
  const pct = Number(strengthSlider.value);
  strengthPct.textContent = `${pct}%`;
  strengthDesc.textContent = strengthDescFor(pct);
}
strengthSlider.addEventListener('input', () => {
  refreshStrengthLabel();
  schedulePreview();
});

$('#btn-pick-lut').addEventListener('click', async () => {
  const p = await bridgeApi.pickLut();
  if (!p) return;
  smoothLutInput.value = p;
  await refreshLutInfo();
});

async function refreshLutInfo() {
  const p = smoothLutInput.value.trim();
  if (!p) {
    smoothLutInfo.textContent = '';
    btnSmooth.disabled = true;
    clearPreview();
    return;
  }
  smoothLutInfo.textContent = 'Đang đọc thông tin LUT…';
  try {
    const res = await bridgeApi.run({ cmd: 'info', path: p });
    if (!res.ok) throw new Error(res.error);
    const title = res.title ? ` · “${res.title}”` : '';
    smoothLutInfo.textContent =
      `Định dạng: ${res.format} · Kích thước: ${fmtSize(res.size)}${title}`;
    btnSmooth.disabled = false;
  } catch (err) {
    smoothLutInfo.textContent = `✖ ${err.message}`;
    btnSmooth.disabled = true;
    clearPreview();
    return;
  }
  schedulePreview();
}

$('#btn-pick-image').addEventListener('click', async () => {
  const p = await bridgeApi.pickImage();
  if (!p) return;
  smoothImageInput.value = p;
  schedulePreview();
});

$('#btn-test-gradient').addEventListener('click', () => {
  smoothImageInput.value = '';
  schedulePreview();
});

$('#btn-smooth-out-dir').addEventListener('click', async () => {
  const dir = await bridgeApi.pickOutputDir();
  if (dir) smoothOutDirInput.value = dir;
});

['#protect-edges', '#use-tricubic', '#smooth-size'].forEach((sel) => {
  $(sel).addEventListener('change', schedulePreview);
});

function smoothOptions() {
  return {
    strength: (100 - Number(strengthSlider.value)) / 100,
    protect_edges: $('#protect-edges').checked,
    target_size: readGridValue($('#smooth-size')),
    use_tricubic: $('#use-tricubic').checked,
    bit_depth_3dl: 12,
    out_dir: smoothOutDirInput.value.trim() || null,
  };
}

async function runSmooth() {
  const lut = smoothLutInput.value.trim();
  if (!lut || btnSmooth.disabled) return;
  btnSmooth.disabled = true;
  clearLog(smoothLog);
  logLine(smoothLog, 'Đang làm mượt LUT… ( tricubic có thể mất vài giây)', 'muted');
  const opts = smoothOptions();
  const t0 = performance.now();
  try {
    const res = await bridgeApi.run({ cmd: 'smooth_batch', files: [lut], options: opts });
    const dt = ((performance.now() - t0) / 1000).toFixed(1);
    if (!res.ok) {
      logLine(smoothLog, `✖ Lỗi: ${res.error}`, 'err');
    } else if (res.errors.length) {
      logLine(smoothLog, `✖ ${res.errors[0].error}`, 'err');
    } else {
      const r = res.results[0];
      logLine(smoothLog, `✔ Đã tạo ${baseOf(r.dst)} (${dt}s)`, 'ok');
      if (autoOpen.checked) await bridgeApi.showInFolder(r.dst);
    }
  } catch (err) {
    logLine(smoothLog, `✖ ${err.message}`, 'err');
  } finally {
    btnSmooth.disabled = false;
    schedulePreview();
  }
}

btnSmooth.addEventListener('click', runSmooth);

/* ---------- Xem trước: canvas zoom / pan ---------- */

function makeViewer(canvas, zoomLabel) {
  const st = { img: null, scale: 1, ox: 0, oy: 0, dragging: false, lastX: 0, lastY: 0 };

  const ctx = canvas.getContext('2d');
  const wrap = canvas.parentElement;

  function fitScale() {
    if (!st.img) return 1;
    return Math.min(canvas.width / st.img.width, canvas.height / st.img.height, 1);
  }

  function draw() {
    ctx.fillStyle = '#0e1116';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    if (!st.img) return;
    const s = st.scale;
    const w = st.img.width * s;
    const h = st.img.height * s;
    ctx.imageSmoothingEnabled = s < 1;
    ctx.drawImage(st.img, st.ox + (canvas.width - w) / 2, st.oy + (canvas.height - h) / 2, w, h);
    zoomLabel.textContent = `${Math.round(s * 100)}%`;
  }

  function setScale(s, cx, cy) {
    if (!st.img) return;
    const ns = Math.min(8, Math.max(0.05, s));
    if (cx !== undefined) {
      // phóng to quanh con trỏ
      const rx = cx - canvas.width / 2 - st.ox;
      const ry = cy - canvas.height / 2 - st.oy;
      const k = ns / st.scale;
      st.ox -= rx * (k - 1);
      st.oy -= ry * (k - 1);
    }
    st.scale = ns;
    draw();
  }

  function reset() {
    if (!st.img) return;
    st.scale = fitScale();
    st.ox = 0; st.oy = 0;
    draw();
  }

  canvas.addEventListener('wheel', (e) => {
    e.preventDefault();
    const rect = canvas.getBoundingClientRect();
    const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
    setScale(st.scale * factor, e.clientX - rect.left, e.clientY - rect.top);
  }, { passive: false });

  canvas.addEventListener('mousedown', (e) => {
    st.dragging = true;
    st.lastX = e.clientX; st.lastY = e.clientY;
    canvas.style.cursor = 'grabbing';
  });
  window.addEventListener('mousemove', (e) => {
    if (!st.dragging) return;
    st.ox += e.clientX - st.lastX;
    st.oy += e.clientY - st.lastY;
    st.lastX = e.clientX; st.lastY = e.clientY;
    draw();
  });
  window.addEventListener('mouseup', () => {
    st.dragging = false;
    canvas.style.cursor = '';
  });

  canvas.addEventListener('dblclick', reset);

  return {
    st,
    fit: reset,
    zoomIn: () => setScale(st.scale * 1.25),
    zoomOut: () => setScale(st.scale / 1.25),
    setImage(dataUrl) {
      const img = new Image();
      img.onload = () => {
        st.img = img;
        reset();
      };
      img.src = dataUrl;
    },
    clear() { st.img = null; st.ox = st.oy = 0; st.scale = 1; draw(); },
  };
}

const pvBeforeFig = $('#pv-before');
const pvAfterFig = $('#pv-after');
const viewerBefore = makeViewer($('#pv-before-canvas') || $('canvas', pvBeforeFig),
  $('.pv-zoom', pvBeforeFig));
const viewerAfter = makeViewer($('#pv-after-canvas') || $('canvas', pvAfterFig),
  $('.pv-zoom', pvAfterFig));

function setEmpty(fig, empty) {
  const hint = $('.canvas-empty', fig);
  if (hint) hint.classList.toggle('hidden', !empty);
  const cv = $('canvas', fig);
  if (cv) cv.style.display = empty ? 'none' : 'block';
}

function clearPreview() {
  viewerBefore.clear();
  viewerAfter.clear();
  setEmpty(pvBeforeFig, true);
  setEmpty(pvAfterFig, true);
}

pvBeforeFig.addEventListener('click', (e) => {
  const act = e.target.closest('[data-act]');
  if (!act) return;
  ({ in: viewerBefore.zoomIn, out: viewerBefore.zoomOut, fit: viewerBefore.fit })[act.dataset.act]();
});
pvAfterFig.addEventListener('click', (e) => {
  const act = e.target.closest('[data-act]');
  if (!act) return;
  ({ in: viewerAfter.zoomIn, out: viewerAfter.zoomOut, fit: viewerAfter.fit })[act.dataset.act]();
});

/* ---------- Tự động cập nhật xem trước (debounce) ---------- */

let previewTimer = null;
let previewSeq = 0;

function schedulePreview() {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(runPreview, 250);
}

async function runPreview() {
  const lut = smoothLutInput.value.trim();
  if (!lut || btnSmooth.disabled) { clearPreview(); return; }
  const seq = ++previewSeq;
  setEmpty(pvBeforeFig, false);
  setEmpty(pvAfterFig, false);
  const opts = smoothOptions();
  try {
    const res = await bridgeApi.run({
      cmd: 'preview',
      lut_path: lut,
      image_path: smoothImageInput.value.trim() || null,
      strength: opts.strength,
      protect_edges: opts.protect_edges,
      target_size: opts.target_size,
      use_tricubic: opts.use_tricubic,
    });
    if (seq !== previewSeq) return; // kết quả cũ
    if (!res.ok) throw new Error(res.error);
    viewerBefore.setImage(res.before);
    viewerAfter.setImage(res.after);
  } catch (err) {
    if (seq !== previewSeq) return;
    clearPreview();
    logLine(smoothLog, `✖ Xem trước: ${err.message}`, 'err');
  }
}

$('#btn-preview-sync').addEventListener('click', () => {
  previewSeq++;
  clearTimeout(previewTimer);
  runPreview();
});

/* ================= Khởi tạo ================= */
setOutExt('xmp');
renderFiles();
refreshStrengthLabel();
clearPreview();