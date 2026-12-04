const { contextBridge, ipcRenderer } = require('electron');
const send = (c, ...a) => ipcRenderer.send(c, ...a);
contextBridge.exposeInMainWorld('xb', {
  go: t => send('go', t), newTab: priv => send('new-tab', !!priv), closeTab: id => send('close-tab', id), switchTab: id => send('switch-tab', id),
  switchProfile: id => send('switch-profile', id), nav: w => send('nav', w), zoom: d => send('zoom', d), overlay: on => send('overlay', on),
  pause: on => send('agent-pause', on), answer: a => send('answer', a), importLogins: () => send('import-logins'),
  find: (t, f) => send('find', t, f), findOpen: on => send('find-open', !!on), devtools: () => send('devtools'), print: () => send('print'), copyUrl: () => send('copy-url'), openDownloads: () => send('open-downloads'),
  bookmark: () => send('bookmark-toggle'), bookmarks: q => ipcRenderer.invoke('bookmarks', q), tabMenu: id => send('tab-menu', id), clearData: () => send('clear-data'), resetAgents: () => send('reset-agents'),
  onFocusFind: fn => ipcRenderer.on('focus-find', fn),
  onState: fn => ipcRenderer.on('state', (_e, s) => fn(s)), onFocusAddress: fn => ipcRenderer.on('focus-address', fn),
});
