import { useState } from 'react'
import ConfidenceBadge from './ConfidenceBadge'
import {
  AddressCompare,
  CandidatesCard,
  LandmarkCard,
  MetaCard,
  ParsedFields,
  PincodeCard,
  ReasonsCard,
  SelfCheckCard,
} from './cards'

const TABS = [
  { id: 'summary', label: 'Summary' },
  { id: 'directory', label: 'Directory' },
  { id: 'landmarks', label: 'Landmarks' },
  { id: 'candidates', label: 'Candidates' },
  { id: 'audit', label: 'Audit' },
]

function mapsLinks(coords) {
  const q = `${coords.latitude},${coords.longitude}`
  return {
    osm: `https://www.openstreetmap.org/?mlat=${coords.latitude}&mlon=${coords.longitude}#map=17/${coords.latitude}/${coords.longitude}`,
    gmaps: `https://www.google.com/maps?q=${q}`,
  }
}

export default function ResultView({ result, audit }) {
  const [tab, setTab] = useState('summary')
  const [copied, setCopied] = useState(false)
  const selected = result.candidate_scores.find((c) => c.id === result.selected_candidate_id)
  const links = result.coordinates ? mapsLinks(result.coordinates) : null

  async function copyCoords() {
    if (!result.coordinates) return
    const text = `${result.coordinates.latitude.toFixed(6)}, ${result.coordinates.longitude.toFixed(6)}`
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 1600)
    } catch {
      setCopied(false)
    }
  }

  return (
    <div>
      {result.needs_verification && (
        <div className="banner bad">
          <h2>Needs verification — low confidence</h2>
          <p>
            {result.verification_note ??
              'Evidence is insufficient or conflicting. PATA did not guess a location.'}
          </p>
          {selected && (
            <p>Best candidate for review: “{selected.label}” ({selected.score}%).</p>
          )}
        </div>
      )}

      <div className="summary-bar">
        <ConfidenceBadge level={result.confidence_level} confidence={result.confidence} />
        {result.degraded_mode && <span className="chip warn">degraded — live OSM/geocoder unavailable</span>}
        {result.coordinates ? (
          <>
            <span className="coord">
              {result.coordinates.latitude.toFixed(5)}, {result.coordinates.longitude.toFixed(5)}
            </span>
            <button type="button" className="linkish" onClick={copyCoords}>
              {copied ? 'Copied' : 'Copy'}
            </button>
            {links && (
              <>
                <a className="linkish" href={links.osm} target="_blank" rel="noreferrer">
                  OSM
                </a>
                <a className="linkish" href={links.gmaps} target="_blank" rel="noreferrer">
                  Maps
                </a>
              </>
            )}
          </>
        ) : (
          <span className="coord">no location selected</span>
        )}
      </div>

      <div className="tabs" role="tablist">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            className={`tab${tab === t.id ? ' active' : ''}`}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'summary' && (
        <>
          <AddressCompare result={result} />
          <ParsedFields result={result} />
          <ReasonsCard result={result} />
          {result.warnings.length > 0 && (
            <div className="banner warn">
              <h2>Warnings</h2>
              <ul style={{ margin: '0.4rem 0 0', paddingLeft: '1.1rem' }}>
                {result.warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
      {tab === 'directory' && <PincodeCard result={result} />}
      {tab === 'landmarks' && <LandmarkCard result={result} />}
      {tab === 'candidates' && <CandidatesCard result={result} />}
      {tab === 'audit' && (
        <>
          <SelfCheckCard result={result} />
          <MetaCard result={result} audit={audit} />
        </>
      )}
    </div>
  )
}
