const { app, BrowserWindow, ipcMain, dialog, shell } = require('electron');
const { spawn, execFileSync } = require('child_process');
const path = require('path');
const fs = require('fs');

const BRIDGE = path.join(__dirname, 'bridge', 'bridge.py');
const LUT_EXTS = new Set(['.xmp', '.cube', '.3dl']);

let pythonBin = null;

function resolvePython() {
  if (pythonBin) return pythonBin;
  const candidates = process.platform === 'win32'
    ? ['python', 'py']
    : ['python3', 'python'];
  for (const cand of candidates) {
    try {
      const out = execFileSync(cand, ['-c', 'import numpy, PIL, sys; print(sys.executable)'], {
        encoding: 'utf8', timeout: 15000, stdio: ['ignore', 'pipe', 'ignore'],
        windowsHide: true,
      }).trim();
      if (out) { pythonBin = cand; return pythonBin; }
    } catch (_) { /* thử ứng viên kế tiếp */ }
  }
  throw new Error('Không tìm thấy Python (cần Python 3.10+ với numpy và Pillow).');
}

function runBridge(payload) {
  return new Promise((resolve, reject) => {
    let bin;
    try { bin = resolvePython(); } catch (err) { return reject(err); }
    const child = spawn(bin, [BRIDGE], { windowsHide: true });
    let stdout = '';
    let stderr = '';
    const timer = setTimeout(() => {
      child.kill();
      reject(new Error('Python bridge quá thời gian chờ.'));
    }, 10 * 60 * 1000);
    child.stdout.on('data', (d) => { stdout += d; });
    child.stderr.on('data', (d) => { stderr += d; });
    child.on('error', (err) => { clearTimeout(timer); reject(err); });
    child.on('close', (code) => {
      clearTimeout(timer);
      if (code !== 0) {
        return reject(new Error(stderr.trim() || `Python thoát với mã ${code}`));
      }
      try {
        resolve(JSON.parse(stdout.trim().split('\n').pop()));
      } catch (err) {
        reject(new Error(`Kết quả bridge không hợp lệ: ${stderr.trim() || err.message}`));
      }
    });
    child.stdin.write(JSON.stringify(payload) + '\n');
    child.stdin.end();
  });
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1320,
    height: 880,
    minWidth: 1080,
    minHeight: 700,
    backgroundColor: '#0e1116',
    icon: path.join(__dirname, 'app-icon.ico'),
    title: 'LUT Studio — Chuyển đổi & Làm mượt LUT 3D',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  win.loadFile(path.join(__dirname, 'renderer', 'index.html'));
}

app.whenReady().then(() => {
  createWindow();
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

/* ---------------- IPC ---------------- */

ipcMain.handle('bridge:run', async (_e, payload) => {
  try {
    return await runBridge(payload);
  } catch (err) {
    return { ok: false, error: err.message };
  }
});

ipcMain.handle('dialog:files', async (e) => {
  const win = BrowserWindow.fromWebContents(e.sender);
  const res = await dialog.showOpenDialog(win, {
    title: 'Chọn tệp LUT',
    filters: [
      { name: 'LUT (xmp, cube, 3dl)', extensions: ['xmp', 'cube', '3dl'] },
      { name: 'Tất cả tệp', extensions: ['*'] },
    ],
    properties: ['openFile', 'multiSelections'],
  });
  return res.canceled ? [] : res.filePaths;
});

ipcMain.handle('dialog:folder', async (e) => {
  const win = BrowserWindow.fromWebContents(e.sender);
  const res = await dialog.showOpenDialog(win, {
    title: 'Chọn thư mục chứa LUT',
    properties: ['openDirectory'],
  });
  return res.canceled ? [] : res.filePaths;
});

ipcMain.handle('dialog:output-dir', async (e) => {
  const win = BrowserWindow.fromWebContents(e.sender);
  const res = await dialog.showOpenDialog(win, {
    title: 'Chọn thư mục xuất',
    properties: ['openDirectory', 'createDirectory'],
  });
  return res.canceled ? '' : res.filePaths[0];
});

ipcMain.handle('dialog:image', async (e) => {
  const win = BrowserWindow.fromWebContents(e.sender);
  const res = await dialog.showOpenDialog(win, {
    title: 'Chọn ảnh xem trước',
    filters: [
      { name: 'Ảnh (jpg, png, webp, bmp, tif)', extensions: ['jpg', 'jpeg', 'png', 'webp', 'bmp', 'tif', 'tiff'] },
    ],
    properties: ['openFile'],
  });
  return res.canceled ? '' : res.filePaths[0];
});

ipcMain.handle('dialog:lut', async (e) => {
  const win = BrowserWindow.fromWebContents(e.sender);
  const res = await dialog.showOpenDialog(win, {
    title: 'Chọn tệp LUT',
    filters: [{ name: 'LUT (xmp, cube, 3dl)', extensions: ['xmp', 'cube', '3dl'] }],
    properties: ['openFile'],
  });
  return res.canceled ? '' : res.filePaths[0];
});

ipcMain.handle('fs:scan-folder', async (_e, dir) => {
  if (!dir) return [];
  try {
    return fs.readdirSync(dir)
      .filter((name) => LUT_EXTS.has(path.extname(name).toLowerCase()))
      .map((name) => path.join(dir, name))
      .sort((a, b) => a.localeCompare(b, 'vi'));
  } catch (_) {
    return [];
  }
});

ipcMain.handle('shell:open-path', async (_e, p) => {
  if (!p) return false;
  const err = await shell.openPath(p);
  return !err;
});

ipcMain.handle('shell:show-in-folder', async (_e, p) => {
  if (p) shell.showItemInFolder(p);
});