// Gives xerm's own pages (pages.html: settings, history, extensions, downloads) their API. Any other page gets nothing.
const { contextBridge, ipcRenderer } = require('electron');
if (location.protocol === 'file:' && location.pathname.endsWith('/electron/pages.html')) {
  const inv = (c, ...a) => ipcRenderer.invoke(c, ...a);
  contextBridge.exposeInMainWorld('xp', {
    cfg: () => inv('cfg:get'), set: p => inv('cfg:set', p), theme: () => inv('about:theme'),
    removeAgent: n => inv('agents:remove', n), importLogins: id => inv('profile:import', id), clearProfile: id => inv('profile:clear', id),
    history: q => inv('history:list', q), removeHistory: u => inv('history:remove', u), clearHistory: r => inv('history:clear', r),
    downloads: () => inv('downloads:list'), showDownload: id => inv('downloads:show', id),
    installExtension: t => inv('ext:install', t), installFolder: () => inv('ext:folder'), chromeExtensions: () => inv('ext:chrome-list'), addChromeExtension: id => inv('ext:chrome-add', id), removeExtension: id => inv('ext:remove', id),
    open: u => ipcRenderer.send('go', u), openTab: u => ipcRenderer.send('open-tab', u),
  });
}
