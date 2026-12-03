const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('xb', {
  go: (text) => ipcRenderer.send('go', text),
  newTab: () => ipcRenderer.send('new-tab'),
  closeTab: (id) => ipcRenderer.send('close-tab', id),
  switchTab: (id) => ipcRenderer.send('switch-tab', id),
  nav: (what) => ipcRenderer.send('nav', what),
  onState: (fn) => ipcRenderer.on('state', (_e, s) => fn(s)),
});
