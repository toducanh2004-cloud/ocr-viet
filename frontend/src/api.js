// Talks to the local OCR server (127.0.0.1). Nothing is sent to the internet.
const bridge = typeof window !== 'undefined' ? window.ocrviet : undefined
export const isDesktop = !!bridge

async function req(path, opts = {}) {
  const r = await fetch(path, opts)
  if (!r.ok) {
    let msg = r.statusText
    try { msg = (await r.json()).detail || msg } catch { /* ignore */ }
    throw new Error(msg)
  }
  const ct = r.headers.get('content-type') || ''
  return ct.includes('json') ? r.json() : r.text()
}

export const api = {
  engines: () => req('/api/engines'),
  settings: () => req('/api/settings'),
  saveSettings: (s) => req('/api/settings', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(s) }),
  jobs: () => req('/api/jobs'),
  text: (id) => req(`/api/jobs/${id}/text`),
  cancel: (id) => req(`/api/jobs/${id}/cancel`, { method: 'POST' }),
  remove: (id) => req(`/api/jobs/${id}`, { method: 'DELETE' }),
  reveal: (id) => req(`/api/jobs/${id}/reveal`, { method: 'POST' }),
  saved: (id, path) =>
    req(`/api/jobs/${id}/saved`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path }) }),
  addPaths: (paths, o) =>
    req('/api/jobs/paths', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ paths, lang: o.lang, fmt: o.fmt, force_ocr: o.forceOcr, save_dir: o.saveTo === 'custom' ? o.customDir : o.saveTo }),
    }),
  upload: (file, o) => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('lang', o.lang)
    fd.append('fmt', o.fmt)
    fd.append('force_ocr', o.forceOcr ? 'true' : 'false')
    return req('/api/jobs/upload', { method: 'POST', body: fd })
  },
}

export const desktop = {
  pickFiles: () => bridge?.pickFiles(),
  pathForFile: (f) => {
    try { return bridge?.pathForFile(f) || '' } catch { return '' }
  },
  openPath: (p) => bridge?.openPath(p),
  saveAs: (name, content) => bridge?.saveAs(name, content),
  pickFolder: (current) => bridge?.pickFolder(current),
}
