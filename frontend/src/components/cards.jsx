import { haversineM } from '../types'

export function Card({ title, subtitle, children }) {
  return (
    <section className="card">
      <h3>{title}</h3>
      {subtitle && <p className="sub">{subtitle}</p>}
      <div className="card-body">{children}</div>
    </section>
  )
}

export function AddressCompare({ result }) {
  return (
    <Card title="Original vs normalized" subtitle="Every correction is auditable">
      <div className="kv" style={{ gridTemplateColumns: '1fr' }}>
        <div className="kv-item">
          <dt>Original</dt>
          <dd className="mono" style={{ whiteSpace: 'normal' }}>
            {result.original_address}
          </dd>
        </div>
        <div className="kv-item">
          <dt>Normalized</dt>
          <dd className="mono" style={{ whiteSpace: 'normal' }}>
            {result.normalized_address}
          </dd>
        </div>
      </div>
      {result.corrections.length > 0 && (
        <div style={{ overflowX: 'auto', marginTop: '0.7rem' }}>
          <table className="table">
            <thead>
              <tr>
                <th>Field</th>
                <th>Original</th>
                <th>Corrected</th>
                <th>Evidence</th>
              </tr>
            </thead>
            <tbody>
              {result.corrections.map((c, i) => (
                <tr key={i}>
                  <td>{c.field}</td>
                  <td className="mono">{c.original}</td>
                  <td className="mono">{c.corrected}</td>
                  <td>
                    {c.reason}
                    <span style={{ display: 'block', color: 'var(--muted)' }}>{c.evidence}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}

const FIELD_LABELS = [
  ['House', 'house'],
  ['Street', 'street'],
  ['Locality', 'locality'],
  ['City', 'city'],
  ['District', 'district'],
  ['State', 'state'],
  ['Pincode', 'pincode'],
  ['Landmark', 'landmark'],
  ['Relation', 'relation'],
]

export function ParsedFields({ result }) {
  const p = result.parsed
  return (
    <Card title="Parsed fields" subtitle={`${p.script} · ${p.language}`}>
      <dl className="kv">
        {FIELD_LABELS.map(([label, key]) => (
          <div className="kv-item" key={key}>
            <dt>{label}</dt>
            <dd title={p[key] ?? ''}>{p[key] ?? '—'}</dd>
          </div>
        ))}
        {p.landmark_category && (
          <div className="kv-item">
            <dt>Landmark type</dt>
            <dd>{p.landmark_category}</dd>
          </div>
        )}
      </dl>
    </Card>
  )
}

export function PincodeCard({ result }) {
  const ev = result.pincode_evidence
  return (
    <Card
      title="India Post directory"
      subtitle={ev.dataset_loaded ? `${ev.record_count.toLocaleString()} live records` : 'Dataset unavailable'}
    >
      {!ev.dataset_loaded ? (
        <p>Directory not loaded — pincode evidence is disabled.</p>
      ) : (
        <>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', marginBottom: '0.6rem' }}>
            <span className={`chip ${ev.valid ? 'ok' : ev.suggested_pincode ? 'warn' : 'bad'}`}>
              {ev.valid ? 'Verified' : ev.suggested_pincode ? 'Corrected' : 'Unverified'}
            </span>
            {ev.queried && (
              <span className="chip">
                queried <span className="mono">{ev.queried}</span>
              </span>
            )}
            {ev.suggested_pincode && (
              <span className="chip warn">
                suggested <span className="mono">{ev.suggested_pincode}</span>
                {ev.suggestion_score != null && ` (${Math.round(ev.suggestion_score)}%)`}
              </span>
            )}
          </div>
          {ev.matches.length > 0 ? (
            <ul className="list-plain">
              {ev.matches.slice(0, 6).map((m, i) => (
                <li key={i} className="kv-item">
                  <strong>{m.office ?? m.locality ?? m.pincode}</strong>
                  {m.district && (
                    <span style={{ color: 'var(--muted)' }}>
                      {' '}
                      · {m.district}, {m.state}
                    </span>
                  )}
                  <span style={{ float: 'right', fontSize: '0.68rem', color: 'var(--muted)' }}>
                    {m.match_type} {m.score}%
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p style={{ color: 'var(--muted)', fontSize: '0.8rem' }}>{ev.note ?? 'No directory records matched.'}</p>
          )}
        </>
      )}
    </Card>
  )
}

export function LandmarkCard({ result }) {
  const lms = result.landmark_evidence
  return (
    <Card title="OpenStreetMap landmarks" subtitle={`${lms.length} live feature${lms.length === 1 ? '' : 's'}`}>
      {lms.length === 0 ? (
        <p style={{ color: 'var(--muted)', fontSize: '0.8rem' }}>
          No OSM landmarks matched near this area
          {result.degraded_mode ? ' (Overpass was unavailable for this request).' : '.'}
        </p>
      ) : (
        <ul className="list-plain">
          {lms.map((lm) => {
            const selected =
              lm.id === result.candidate_scores.find((c) => c.id === result.selected_candidate_id)?.matched_landmark_id
            const distToSelected =
              selected && result.coordinates
                ? Math.round(haversineM(result.coordinates, { latitude: lm.latitude, longitude: lm.longitude }))
                : null
            return (
              <li
                key={lm.id}
                className="kv-item"
                style={selected ? { borderColor: 'color-mix(in srgb, var(--accent-2) 50%, var(--border))' } : undefined}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: '0.4rem' }}>
                  <strong>{lm.name}</strong>
                  <span className="chip ok">{(lm.name_match_score * 100).toFixed(0)}% name</span>
                </div>
                <div style={{ color: 'var(--muted)', fontSize: '0.72rem', marginTop: '0.2rem' }}>
                  {lm.category ?? 'poi'} · osm:{lm.id} · {lm.matched_via}
                  {lm.distance_from_context_m != null && <> · {Math.round(lm.distance_from_context_m)} m from pincode</>}
                  {distToSelected != null && <> · {distToSelected} m from resolution</>}
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </Card>
  )
}

export function CandidatesCard({ result }) {
  const cands = result.candidate_scores
  if (cands.length === 0) return null
  return (
    <Card title="Candidate comparison" subtitle="Deterministic weighted scoring">
      <div className="history">
        {cands.map((cand) => {
          const isSelected = cand.id === result.selected_candidate_id
          return (
            <div key={cand.id} className="kv-item" style={{ padding: '0.7rem' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: '0.5rem', alignItems: 'center' }}>
                <div>
                  {isSelected && <span className="chip ok" style={{ marginRight: '0.4rem' }}>Selected</span>}
                  <strong>{cand.label}</strong>
                </div>
                <span className="mono">{cand.score}%</span>
              </div>
              <div className="progress-bar" style={{ marginTop: '0.45rem' }}>
                <i style={{ width: `${cand.score}%` }} />
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.3rem', marginTop: '0.5rem' }}>
                {Object.entries(cand.components).map(([k, v]) => (
                  <span key={k} className="chip" title={v < 0 ? 'not applicable' : `${k}: ${(v * 100).toFixed(0)}%`}>
                    {k} {v < 0 ? 'n/a' : `${(v * 100).toFixed(0)}%`}
                  </span>
                ))}
                <span className="chip">src {cand.source}</span>
                {cand.distance_to_landmark_m != null && (
                  <span className="chip">{Math.round(cand.distance_to_landmark_m)} m to landmark</span>
                )}
              </div>
              {cand.notes.length > 0 && (
                <p style={{ margin: '0.4rem 0 0', fontSize: '0.72rem', color: 'var(--muted)' }}>{cand.notes.join(' ')}</p>
              )}
            </div>
          )
        })}
      </div>
    </Card>
  )
}

export function SelfCheckCard({ result }) {
  const icons = { pass: '✓', warn: '!', fail: '✕', skip: '–' }
  const colors = { pass: 'var(--good)', warn: 'var(--warn)', fail: 'var(--bad)', skip: 'var(--muted)' }
  return (
    <Card title="Self-check" subtitle="Run before any location is returned">
      <ul className="list-plain">
        {result.self_check.checks.map((chk, i) => (
          <li key={i} style={{ display: 'flex', gap: '0.45rem' }}>
            <span style={{ color: colors[chk.status], fontWeight: 700, width: '0.9rem' }}>{icons[chk.status]}</span>
            <span>
              <strong>{chk.name}</strong>
              <span style={{ color: 'var(--muted)' }}> — {chk.detail}</span>
            </span>
          </li>
        ))}
      </ul>
      {result.self_check.penalties.length > 0 && (
        <p style={{ margin: '0.5rem 0 0', fontSize: '0.72rem', color: 'var(--warn)' }}>
          Adjustments: {result.self_check.penalties.join(' · ')}
        </p>
      )}
    </Card>
  )
}

export function MetaCard({ result, audit }) {
  const t = result.timing
  const c = result.estimated_cost
  return (
    <Card title="Processing" subtitle={`request ${result.request_id.slice(0, 8)}`}>
      <div className="stat-grid">
        <div className="stat">
          <p>Total</p>
          <strong>{t.total_ms} ms</strong>
        </div>
        <div className="stat">
          <p>Internal</p>
          <strong>{t.internal_ms} ms</strong>
        </div>
        <div className="stat">
          <p>External APIs</p>
          <strong>{t.external_ms} ms</strong>
        </div>
        <div className="stat">
          <p>Est. cost</p>
          <strong>${c.usd.toFixed(6)}</strong>
        </div>
      </div>
      <p style={{ margin: '0.65rem 0 0', fontSize: '0.72rem', color: 'var(--muted)' }}>
        Stages: {Object.entries(t.stages_ms).map(([k, v]) => `${k} ${v}ms`).join(' · ')}
      </p>
      <p style={{ margin: '0.25rem 0 0', fontSize: '0.72rem', color: 'var(--muted)' }}>
        LLM {c.llm_calls} · OSM {c.osm_calls} (cache {c.osm_cache_hits}) · geocoder {c.geocoder_calls}
      </p>
      {audit && (
        <p style={{ margin: '0.45rem 0 0', fontSize: '0.72rem', color: 'var(--muted)' }}>
          Audit stored at {audit.timestamp_utc} · hash {audit.address_hash_prefix} · raw address not persisted
        </p>
      )}
      {c.notes.map((n, i) => (
        <p key={i} style={{ margin: '0.25rem 0 0', fontSize: '0.72rem', color: 'var(--muted)' }}>
          {n}
        </p>
      ))}
    </Card>
  )
}

export function ReasonsCard({ result }) {
  return (
    <Card title="Why this location">
      <ol style={{ margin: 0, paddingLeft: '1.1rem' }}>
        {result.reasons.map((r, i) => (
          <li key={i} style={{ marginBottom: '0.35rem', color: 'var(--text-2)' }}>
            {r}
          </li>
        ))}
      </ol>
    </Card>
  )
}
