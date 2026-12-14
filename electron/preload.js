const { contextBridge, ipcRenderer, webUtils } = require('electron')

contextBridge.exposeInMainWorld('ocrviet', {
  pickFiles: () => ipcRenderer.invoke('pick-files'),
  pathForFile: (file) => webUtils.getPathForFile(file),
  openPath: (p) => ipcRenderer.invoke('open-path', p),
})
