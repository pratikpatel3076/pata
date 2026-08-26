import { useEffect, useRef, useState } from 'react'
import AddressForm from './components/AddressForm'
import ResultView from './components/ResultView'
import MapPanel from './components/MapPanel'
import { getConfig, getEvidence, getHealth, postResolve } from './api'

export default function App() {
  const [theme, setTheme] = useState(() => {
    const saved = localStorage.getItem('pata-theme')
    if (saved === 'light' || saved === 'dark') return saved
    return window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'
  })
  const [address, setAddress] = useState('')
  const [result, setResult] = useState(null)
  const [audit, setAudit] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [health, setHealth] = useState(null)
  const [config, setConfig] = useState(null)
  const [history, setHistory] = useState([])
  const abortRef = useRef(null)

  useEffect(() => {
    document.documentElement.classList.toggle('theme-light', theme === 'light')
    localStorage.setItem('pata-theme', theme)
  }, [theme])

  useEffect(() => {
    let cancelled = false
    async function load() {
      try {
        const [h, c] = await Promise.all([getHealth(), getConfig()])
        if (!cancelled) {
          setHealth(h)
          setConfig(c)
        }
      } catch {
        if (!cancelled) {
          setHealth(null)
          setConfig(null)
        }
      }
    }
    load()
    const id = setInterval(load, 30000)
    return () => {
      cancelled = true
      clearInterval(id)
    }
  }, [])

  async function resolve() {
    if (address.trim().length < 4) return
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setLoading(true)
    setError(null)
    setResult(null)
    setAudit(null)
    try {
      const resp = await postResolve(address.trim(), controller.signal)
      setResult(resp)
      setHistory((prev) => {
        const next = [
          {
            id: resp.request_id,
            address: address.trim(),
            confidence: resp.confidence,
            level: resp.confidence_level,
          },
          ...prev.filter((h) => h.address !== address.trim()),
        ]
        return next.slice(0, 6)
      })
      try {
        const entry = await getEvidence(resp.request_id)
        setAudit(entry)
      } catch {
        setAudit(null)
      }
    } catch (e) {
      if (e?.name === 'AbortError') return
      setError(e instanceof Error ? e.message : 'Resolution failed')
    } finally {
      setLoading(false)
    }
  }

  const selected = result?.candidate_scores.find((c) => c.id === result.selected_candidate_id)
  const maxLength = config?.max_address_chars ?? 400

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">प</div>
          <div>
            <h1>PATA</h1>
            <p>Indian address intelligence</p>
          </div>
        </div>
        <div className="topbar-meta">
          {health ? (
            <>
              <span className={`chip ${health.status === 'ok' ? 'ok' : 'warn'}`}>
                <span className="dot" /> API {health.status}
              </span>
              <span className="chip">
                India Post {health.dataset_records.toLocaleString()} PINs
              </span>
              <span className="chip hide-sm">
                OSM {config?.overpass_enabled ? 'live' : 'off'}
              </span>
              <span className="chip hide-md">
                Nominatim {config?.geocoder_enabled ? 'live' : 'off'}
              </span>
              <span className="chip hide-lg">
                {health.llm_configured ? 'LLM assist' : 'Deterministic'}
              </span>
            </>
          ) : (
            <span className="chip bad">backend unreachable</span>
          )}
          <button
            type="button"
            className="icon-btn"
            onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
            title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
            aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
          >
            {theme === 'dark' ? '☀' : '☾'}
          </button>
        </div>
      </header>

      <div className="workspace">
        <AddressForm
          value={address}
          onChange={setAddress}
          onSubmit={resolve}
          loading={loading}
          maxLength={maxLength}
        />

        <div className="stage">
          <section className="map-pane">
            {!result && !loading && (
              <div className="map-overlay empty-map-copy">
                <h2>Live map, live directory</h2>
                <p>
                  Submit any real Indian address. Results come from the bundled India Post
                  pincode file, Nominatim, and OpenStreetMap — not a canned demo payload.
                </p>
              </div>
            )}
            <div className="map-overlay map-legend">
              <div className="legend-item">
                <span className="swatch" style={{ background: '#6f9fc4' }} /> Resolution
              </div>
              <div className="legend-item">
                <span className="swatch" style={{ background: '#3dba8b' }} /> OSM landmark
              </div>
              <div className="legend-item">
                <span className="swatch" style={{ background: '#8b96a5' }} /> Other candidate
              </div>
              <div className="legend-item">
                <span className="swatch" style={{ background: '#d4a017' }} /> Pincode area
              </div>
            </div>
            <MapPanel
              theme={theme}
              resolved={result?.coordinates ?? null}
              landmarks={result?.landmark_evidence ?? []}
              candidates={(result?.candidate_scores ?? []).filter((c) => c.id !== result?.selected_candidate_id)}
              pinCentroid={result?.pincode_evidence?.centroid ?? null}
              selectedLandmarkId={selected?.matched_landmark_id ?? null}
            />
          </section>

          <aside className="inspector">
            {error && (
              <div className="banner bad">
                <h2>Could not resolve</h2>
                <p>{error}</p>
              </div>
            )}
            {loading && (
              <div className="card">
                <h3>Gathering live evidence</h3>
                <p className="sub">Parsing the address, querying the India Post directory, then OpenStreetMap.</p>
              </div>
            )}
            {!loading && result && <ResultView result={result} audit={audit} />}
            {!loading && !result && !error && (
              <>
                <div className="card">
                  <h3>Live data sources</h3>
                  <div className="card-body sources">
                    <div className="source-row">
                      <span className={`chip ${health?.dataset_loaded ? 'ok' : 'bad'}`}>
                        {health?.dataset_loaded ? 'connected' : 'offline'}
                      </span>
                      <div>
                        <strong>India Post pincode directory</strong>
                        <span>
                          {(health?.dataset_records ?? config?.dataset_records ?? 0).toLocaleString()} records loaded
                          in this backend process.
                        </span>
                      </div>
                    </div>
                    <div className="source-row">
                      <span className={`chip ${config?.overpass_enabled ? 'ok' : 'warn'}`}>
                        {config?.overpass_enabled ? 'enabled' : 'disabled'}
                      </span>
                      <div>
                        <strong>OpenStreetMap Overpass</strong>
                        <span>Landmark search around the pincode or geocoder context.</span>
                      </div>
                    </div>
                    <div className="source-row">
                      <span className={`chip ${config?.geocoder_enabled ? 'ok' : 'warn'}`}>
                        {config?.geocoder_enabled ? 'enabled' : 'disabled'}
                      </span>
                      <div>
                        <strong>Nominatim geocoder</strong>
                        <span>Used only when a pincode coordinate is unavailable.</span>
                      </div>
                    </div>
                  </div>
                </div>
                {history.length > 0 && (
                  <div className="card">
                    <h3>This session</h3>
                    <p className="sub">Held in memory only — not written to the server.</p>
                    <div className="card-body history">
                      {history.map((item) => (
                        <button key={item.id} type="button" onClick={() => setAddress(item.address)}>
                          <strong>
                            {item.level} · {item.confidence}%
                          </strong>
                          <div style={{ color: 'var(--muted)', fontSize: '0.75rem' }}>{item.address}</div>
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}
          </aside>
        </div>
      </div>

      <footer className="footer-note">
        Raw addresses are processed in memory and never stored. Map tiles © OpenStreetMap contributors, © CARTO.
        {config?.version ? ` · ${config.app_name} ${config.version}` : ''}
      </footer>
    </div>
  )
}
