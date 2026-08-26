import { useState } from 'react'
import StageProgress from './StageProgress'
import { LIVE_EXAMPLES } from '../data/demoAddresses'

export default function AddressForm({ value, onChange, onSubmit, loading, maxLength }) {
  const [showAll, setShowAll] = useState(false)
  const visible = showAll ? LIVE_EXAMPLES : LIVE_EXAMPLES.slice(0, 6)

  return (
    <section className="composer">
      <div className="composer-label">
        <strong>Live address</strong>
        <span>
          {value.length}/{maxLength} · resolved against India Post + OSM
        </span>
      </div>
      <div className="composer-row">
        <textarea
          id="address"
          rows={3}
          maxLength={maxLength}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder="Paste a real Indian address — Hindi, Hinglish, or incomplete is fine."
          className="address-field"
          onKeyDown={(e) => {
            if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') onSubmit()
          }}
        />
        <button
          type="button"
          onClick={onSubmit}
          disabled={loading || value.trim().length < 4}
          className="primary-btn"
        >
          {loading ? 'Resolving…' : 'Resolve'}
        </button>
      </div>
      <StageProgress active={loading} />
      <div className="examples">
        <p>Live examples</p>
        {visible.map((ex) => (
          <button
            key={ex.label}
            type="button"
            title={`${ex.note}\n\n${ex.address}${ex.latitude != null ? `\n\nGPS reference: ${ex.latitude}, ${ex.longitude}` : ''}`}
            onClick={() => onChange(ex.address)}
            className="example-btn"
          >
            {ex.label}
          </button>
        ))}
        {!showAll && (
          <button type="button" onClick={() => setShowAll(true)} className="example-btn">
            +{LIVE_EXAMPLES.length - visible.length} more
          </button>
        )}
      </div>
    </section>
  )
}
