import { useCallback, useEffect, useRef, useState } from 'react'
import { api, desktop, isDesktop } from './api.js'

const ACCEPT = '.pdf,.png,.jpg,.jpeg,.tif,.tiff,.bmp,.webp'
const OK_EXT = ACCEPT.split(',')

const METHOD_LABEL = {
  'text-layer': 'có sẵn chữ',
  tesseract: 'OCR tiếng Anh',
  vietocr: 'OCR tiếng Việt',
  empty: 'trang trống',
}

function Segmented({ value, onChange, options }) {
  return (
    <div className="seg">
      {options.map(([v, label]) => (
        <button key={v} className={value === v ? 'on' : ''} onClick={() => onChange(v)} type="button">
          {label}
        </button>
      ))}
    </div>
  )
}

function fmtSeconds(s) {
  if (!s) return ''
  if (s < 60) return `${Math.round(s)} giây`
  return `${Math.floor(s / 60)} phút ${Math.round(s % 60)} giây`
}

function JobCard({ job, onView, onCopy, onReveal, onSaveAs, onCancel, onRemove, copied }) {
  const pct = job.total ? Math.round((job.done / job.total) * 100) : 0
  const running = job.status === 'running' || job.status === 'queued'
  const methods = Object.entries(job.methods || {})
    .map(([k, n]) => `${n} trang ${METHOD_LABEL[k] || k}`)
    .join(' · ')
  return (
    <div className={`job ${job.status}`}>
      <div className="job-head">
        <div className="file-icon">{job.name.toLowerCase().endsWith('.pdf') ? 'PDF' : 'ẢNH'}</div>
        <div className="job-info">
          <div className="job-name" title={job.source}>{job.name}</div>
          <div className="job-msg">
            {job.status === 'queued' && 'Đang chờ đến lượt…'}
            {job.status === 'running' && (job.total ? `Trang ${job.done}/${job.total} · ${job.message}` : job.message)}
            {job.status === 'done' && `Xong trong ${fmtSeconds(job.seconds)} · ${methods}`}
            {job.status === 'error' && `Lỗi: ${job.error}`}
            {job.status === 'cancelled' && 'Đã huỷ'}
          </div>
        </div>
        {running && <button className="link" onClick={onCancel}>Huỷ</button>}
        {!running && <button className="link muted" onClick={onRemove} title="Xoá khỏi danh sách">✕</button>}
      </div>
      {running && (
        <div className="bar"><div style={{ width: `${job.status === 'queued' ? 0 : Math.max(pct, 3)}%` }} /></div>
      )}
      {job.status === 'done' && (
        <>
          {job.note && <div className="note">{job.note}</div>}
          {job.output && <div className="saved">Đã lưu: <span>{job.output}</span></div>}
          <div className="actions">
            <button className="primary" onClick={onCopy}>{copied ? '✓ Đã copy' : 'Copy toàn bộ chữ'}</button>
            <button onClick={onView}>Xem kết quả</button>
            <button onClick={onSaveAs}>Lưu thành…</button>
            {job.output && <button onClick={onReveal}>Mở thư mục chứa file</button>}
          </div>
        </>
      )}
    </div>
  )
}

export default function App() {
  const [lang, setLang] = useState('auto')
  const [fmt, setFmt] = useState('md')
  const [forceOcr, setForceOcr] = useState(false)
  const [saveTo, setSaveTo] = useState('downloads')
  const [customDir, setCustomDir] = useState('')
  const [downloadsDir, setDownloadsDir] = useState('')
  const [loaded, setLoaded] = useState(false)
  const [jobs, setJobs] = useState([])
  const [engines, setEngines] = useState(null)
  const [drag, setDrag] = useState(false)
  const [error, setError] = useState('')
  const [preview, setPreview] = useState(null)
  const [copiedId, setCopiedId] = useState(null)
  const inputRef = useRef(null)

  // settings are kept by the local engine in a file (the app's address changes every launch)
  useEffect(() => {
    api.settings().then((s) => {
      if (s.lang) setLang(s.lang)
      if (s.fmt) setFmt(s.fmt)
      if (s.saveTo) setSaveTo(s.saveTo)
      if (s.customDir) setCustomDir(s.customDir)
      setDownloadsDir(s.downloads || '')
    }).catch(() => {}).finally(() => setLoaded(true))
  }, [])
  useEffect(() => {
    if (loaded) api.saveSettings({ lang, fmt, saveTo, customDir }).catch(() => {})
  }, [loaded, lang, fmt, saveTo, customDir])

  const chooseFolder = async () => {
    const d = await desktop.pickFolder(customDir)
    if (d) { setCustomDir(d); setSaveTo('custom') }
    else if (!customDir) setSaveTo('downloads')
  }
  const onSaveTo = (v) => {
    if (v === 'custom' && !customDir) { chooseFolder(); return }
    setSaveTo(v)
  }

  useEffect(() => {
    let alive = true
    const tick = async () => {
      try {
        const j = await api.jobs()
        if (alive) setJobs(j)
      } catch { /* server starting */ }
    }
    tick()
    const t = setInterval(tick, 800)
    api.engines().then((e) => alive && setEngines(e)).catch(() => {})
    return () => { alive = false; clearInterval(t) }
  }, [])

  const opts = { lang, fmt, forceOcr, saveTo, customDir }

  const addFiles = useCallback(async (files) => {
    setError('')
    const list = [...files].filter((f) => OK_EXT.some((e) => f.name.toLowerCase().endsWith(e)))
    if (!list.length) {
      setError('Chỉ nhận file PDF hoặc ảnh (PNG, JPG, TIFF, BMP, WEBP).')
      return
    }
    try {
      const paths = isDesktop ? list.map((f) => desktop.pathForFile(f)).filter(Boolean) : []
      if (paths.length === list.length) {
        await api.addPaths(paths, opts)
      } else {
        for (const f of list) await api.upload(f, opts)
      }
      setJobs(await api.jobs())
    } catch (e) {
      setError(String(e.message || e))
    }
  }, [lang, fmt, forceOcr, saveTo, customDir]) // eslint-disable-line react-hooks/exhaustive-deps

  const pick = async () => {
    if (isDesktop) {
      const paths = await desktop.pickFiles()
      if (paths?.length) {
        try {
          await api.addPaths(paths, opts)
          setJobs(await api.jobs())
        } catch (e) { setError(String(e.message || e)) }
      }
    } else {
      inputRef.current?.click()
    }
  }

  const copy = async (job) => {
    const text = await api.text(job.id)
    await navigator.clipboard.writeText(text)
    setCopiedId(job.id)
    setTimeout(() => setCopiedId(null), 2000)
  }

  const saveAs = async (job) => {
    const text = await api.text(job.id)
    const name = job.name.replace(/\.[^.]+$/, '') + (job.format === 'txt' ? '.ocr.txt' : '.ocr.md')
    if (isDesktop) {
      const p = await desktop.saveAs(name, text)
      if (p) setJobs(await api.saved(job.id, p).then(() => api.jobs()))
    } else {
      const a = document.createElement('a')
      a.href = `/api/jobs/${job.id}/download`
      a.download = name
      a.click()
    }
  }

  const view = async (job) => setPreview({ job, text: await api.text(job.id) })

  const enginesOk = engines && (engines.tesseract || engines.vietocr)

  return (
    <div className="app">
      <header>
        <div>
          <h1>OCR Việt</h1>
          <p>Chuyển PDF scan và ảnh thành chữ (tiếng Anh + tiếng Việt)</p>
        </div>
        <div className="badge" title="Mọi xử lý diễn ra trên máy này. Không có dữ liệu nào được gửi ra Internet.">
          🔒 Chạy trên máy, không gửi dữ liệu ra ngoài
        </div>
      </header>

      <div
        className={`drop ${drag ? 'drag' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); addFiles(e.dataTransfer.files) }}
        onClick={pick}
        role="button"
        tabIndex={0}
      >
        <div className="drop-icon">📄</div>
        <div className="drop-title">Kéo thả file PDF hoặc ảnh vào đây</div>
        <div className="drop-sub">hoặc</div>
        <button className="primary big" type="button" onClick={(e) => { e.stopPropagation(); pick() }}>Chọn file…</button>
        <div className="drop-hint">Có thể chọn nhiều file cùng lúc. {!isDesktop || saveTo === 'downloads' ? 'Kết quả được lưu vào thư mục Downloads (đuôi .ocr.md / .ocr.txt).' : saveTo === 'source' ? 'Kết quả được lưu cạnh file gốc. Nếu thư mục đó không cho ghi, app tự lưu vào Downloads.' : 'Kết quả được lưu vào thư mục anh đã chọn. Nếu không ghi được, app tự lưu vào Downloads.'}</div>
        <input ref={inputRef} type="file" accept={ACCEPT} multiple hidden onChange={(e) => { addFiles(e.target.files); e.target.value = '' }} />
      </div>

      <div className="options">
        <div className="opt">
          <label>Ngôn ngữ trong tài liệu</label>
          <Segmented value={lang} onChange={setLang} options={[['auto', 'Tự nhận biết'], ['en', 'Tiếng Anh'], ['vi', 'Tiếng Việt']]} />
        </div>
        <div className="opt">
          <label>Lưu kết quả dạng</label>
          <Segmented value={fmt} onChange={setFmt} options={[['md', 'Markdown (.md) – cho AI'], ['txt', 'Văn bản (.txt)']]} />
        </div>
        {isDesktop && (
          <div className="opt">
            <label>Lưu kết quả vào</label>
            <Segmented value={saveTo} onChange={onSaveTo} options={[['downloads', 'Downloads'], ['source', 'Cạnh file gốc'], ['custom', 'Thư mục khác…']]} />
            {saveTo === 'downloads' && downloadsDir && (
              <div className="folder">📁 <span title={downloadsDir}>{downloadsDir}</span></div>
            )}
            {saveTo === 'custom' && customDir && (
              <div className="folder">📁 <span title={customDir}>{customDir}</span> <button className="link" type="button" onClick={chooseFolder}>Đổi…</button></div>
            )}
          </div>
        )}
        <label className="check">
          <input type="checkbox" checked={forceOcr} onChange={(e) => setForceOcr(e.target.checked)} />
          OCR lại cả những trang đã có chữ (khi chữ copy ra bị lỗi font)
        </label>
      </div>

      {error && <div className="error">{error}</div>}

      {jobs.length > 0 && (
        <section className="jobs">
          <h2>File đã xử lý</h2>
          {jobs.map((j) => (
            <JobCard
              key={j.id}
              job={j}
              copied={copiedId === j.id}
              onView={() => view(j)}
              onCopy={() => copy(j)}
              onReveal={() => api.reveal(j.id)}
              onSaveAs={() => saveAs(j)}
              onCancel={() => api.cancel(j.id)}
              onRemove={() => api.remove(j.id).then(() => setJobs((x) => x.filter((y) => y.id !== j.id)))}
            />
          ))}
        </section>
      )}

      <footer>
        {!engines && 'Đang khởi động bộ OCR…'}
        {engines && enginesOk && (
          <>Bộ OCR sẵn sàng: {engines.tesseract ? '✓ Tiếng Anh (Tesseract)' : '✗ Tiếng Anh'} · {engines.vietocr ? '✓ Tiếng Việt (PaddleOCR + VietOCR)' : '✗ Tiếng Việt'}</>
        )}
        {engines && !enginesOk && <span className="err">Không tải được bộ OCR. Hãy cài lại ứng dụng.</span>}
      </footer>

      {preview && (
        <div className="modal" onClick={() => setPreview(null)}>
          <div className="sheet" onClick={(e) => e.stopPropagation()}>
            <div className="sheet-head">
              <strong>{preview.job.name}</strong>
              <div className="actions">
                <button className="primary" onClick={() => copy(preview.job)}>{copiedId === preview.job.id ? '✓ Đã copy' : 'Copy toàn bộ'}</button>
                <button onClick={() => setPreview(null)}>Đóng</button>
              </div>
            </div>
            <textarea readOnly value={preview.text} />
          </div>
        </div>
      )}
    </div>
  )
}
