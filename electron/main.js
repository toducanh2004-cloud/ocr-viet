// OCR Viet desktop shell: starts the local OCR engine and shows the UI.
const { app, BrowserWindow, dialog, ipcMain, shell, Menu } = require('electron')
const { spawn, execFile } = require('child_process')
const fs = require('fs')
const http = require('http')
const net = require('net')
const os = require('os')
const path = require('path')

let win = null
let engine = null
let port = 0

if (!app.requestSingleInstanceLock()) {
  app.quit()
}
app.on('second-instance', () => {
  if (win) {
    if (win.isMinimized()) win.restore()
    win.focus()
  }
})

function engineCommand() {
  if (app.isPackaged) {
    const exe = process.platform === 'win32' ? 'ocrviet-engine.exe' : 'ocrviet-engine'
    return { cmd: path.join(process.resourcesPath, 'backend', exe), args: [] }
  }
  // dev: use the Python package directly
  return { cmd: process.env.OCRVIET_PYTHON || 'python', args: ['-m', 'ocrviet'] }
}

// A stable command for scripts / Claude: %USERPROFILE%\OCRViet\ocrviet.cmd -> installed engine
function writeLauncher() {
  try {
    const { cmd, args } = engineCommand()
    const dir = path.join(os.homedir(), 'OCRViet')
    fs.mkdirSync(dir, { recursive: true })
    if (process.platform === 'win32') {
      fs.writeFileSync(path.join(dir, 'ocrviet.cmd'), `@echo off\r\nchcp 65001 >nul\r\n"${cmd}" ${args.join(' ')} %*\r\n`)
    } else {
      const f = path.join(dir, 'ocrviet')
      fs.writeFileSync(f, `#!/bin/sh\nexec "${cmd}" ${args.join(' ')} "$@"\n`)
      fs.chmodSync(f, 0o755)
    }
    fs.writeFileSync(path.join(dir, 'engine-path.txt'), cmd)
  } catch (e) {
    console.error('launcher', e)
  }
}

function freePort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer()
    s.listen(0, '127.0.0.1', () => {
      const p = s.address().port
      s.close(() => resolve(p))
    })
    s.on('error', reject)
  })
}

function waitHealthy(timeoutMs) {
  const start = Date.now()
  return new Promise((resolve, reject) => {
    const tryOnce = () => {
      const req = http.get({ host: '127.0.0.1', port, path: '/api/health', timeout: 2000 }, (res) => {
        res.resume()
        if (res.statusCode === 200) return resolve()
        retry()
      })
      req.on('error', retry)
      req.on('timeout', () => { req.destroy(); retry() })
    }
    const retry = () => {
      if (engine && engine.exitCode !== null) return reject(new Error('Bộ OCR dừng đột ngột (mã ' + engine.exitCode + ')'))
      if (Date.now() - start > timeoutMs) return reject(new Error('Bộ OCR khởi động quá lâu'))
      setTimeout(tryOnce, 400)
    }
    tryOnce()
  })
}

async function startEngine() {
  port = await freePort()
  const { cmd, args } = engineCommand()
  const logFile = path.join(app.getPath('userData'), 'engine.log')
  const out = fs.openSync(logFile, 'a')
  engine = spawn(cmd, [...args, 'serve', '--port', String(port)], {
    windowsHide: true,
    stdio: ['ignore', out, out],
    env: { ...process.env, PYTHONIOENCODING: 'utf-8', OCRVIET_DOWNLOADS: app.getPath('downloads') },
  })
  engine.on('error', (e) => console.error('engine error', e))
  await waitHealthy(120000)
}

function stopEngine() {
  if (!engine || engine.exitCode !== null) return
  if (process.platform === 'win32') {
    execFile('taskkill', ['/pid', String(engine.pid), '/T', '/F'], () => {})
  } else {
    engine.kill()
  }
}

const SPLASH = `data:text/html;charset=utf-8,${encodeURIComponent(`<!doctype html><html><body style="margin:0;height:100vh;display:grid;place-items:center;font-family:Segoe UI,Arial;background:#f5f7fa;color:#1d2433">
<div style="text-align:center"><div style="font-size:28px;font-weight:700">OCR Việt</div><div style="margin-top:10px;color:#667085">Đang khởi động bộ OCR… (lần đầu có thể mất 10–20 giây)</div></div></body></html>`)}`

async function createWindow() {
  Menu.setApplicationMenu(null)
  win = new BrowserWindow({
    width: 1000,
    height: 860,
    minWidth: 720,
    minHeight: 600,
    title: 'OCR Việt',
    backgroundColor: '#f5f7fa',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false },
  })
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://')) shell.openExternal(url)
    return { action: 'deny' }
  })
  win.webContents.on('will-navigate', (e, url) => {
    if (!url.startsWith(`http://127.0.0.1:${port}`)) e.preventDefault()
  })
  await win.loadURL(SPLASH)
  try {
    await startEngine()
    await win.loadURL(`http://127.0.0.1:${port}/`)
  } catch (e) {
    dialog.showErrorBox('OCR Việt', `Không khởi động được bộ OCR.\n\n${e.message}\n\nHãy thử mở lại ứng dụng hoặc cài lại.`)
    app.quit()
  }
}

ipcMain.handle('pick-files', async () => {
  const r = await dialog.showOpenDialog(win, {
    title: 'Chọn file PDF hoặc ảnh',
    properties: ['openFile', 'multiSelections'],
    filters: [
      { name: 'PDF và ảnh', extensions: ['pdf', 'png', 'jpg', 'jpeg', 'tif', 'tiff', 'bmp', 'webp'] },
      { name: 'Tất cả file', extensions: ['*'] },
    ],
  })
  return r.canceled ? [] : r.filePaths
})
ipcMain.handle('open-path', (_e, p) => shell.openPath(p))
ipcMain.handle('pick-folder', async (_e, current) => {
  const r = await dialog.showOpenDialog(win, {
    title: 'Chọn thư mục lưu kết quả OCR',
    defaultPath: current || app.getPath('downloads'),
    properties: ['openDirectory', 'createDirectory'],
  })
  return r.canceled || !r.filePaths.length ? null : r.filePaths[0]
})
ipcMain.handle('save-as', async (_e, defaultName, content) => {
  const r = await dialog.showSaveDialog(win, {
    title: 'Lưu kết quả OCR',
    defaultPath: path.join(app.getPath('downloads'), defaultName),
    filters: [
      { name: defaultName.endsWith('.txt') ? 'Văn bản' : 'Markdown', extensions: [defaultName.endsWith('.txt') ? 'txt' : 'md'] },
      { name: 'Tất cả file', extensions: ['*'] },
    ],
  })
  if (r.canceled || !r.filePath) return null
  fs.writeFileSync(r.filePath, content, 'utf8')
  return r.filePath
})

app.whenReady().then(() => {
  writeLauncher()
  createWindow()
})
app.on('window-all-closed', () => app.quit())
app.on('before-quit', stopEngine)
app.on('quit', stopEngine)
