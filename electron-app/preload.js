const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('api', {
  run: (payload) => ipcRenderer.invoke('bridge:run', payload),
  pickFiles: () => ipcRenderer.invoke('dialog:files'),
  pickFolder: () => ipcRenderer.invoke('dialog:folder'),
  pickOutputDir: () => ipcRenderer.invoke('dialog:output-dir'),
  pickImage: () => ipcRenderer.invoke('dialog:image'),
  pickLut: () => ipcRenderer.invoke('dialog:lut'),
  scanFolder: (dir) => ipcRenderer.invoke('fs:scan-folder', dir),
  openPath: (p) => ipcRenderer.invoke('shell:open-path', p),
  showInFolder: (p) => ipcRenderer.invoke('shell:show-in-folder', p),
  getPathForFile: (file) => {
    try { return webUtils.getPathForFile(file); } catch (_) { return null; }
  },
});