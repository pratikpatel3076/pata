const STAGES = ['Parsing', 'Pincode directory', 'OpenStreetMap', 'Scoring', 'Self-check']

export default function StageProgress({ active }) {
  if (!active) return null
  return (
    <div className="stage-row" aria-live="polite">
      {STAGES.map((stage, i) => (
        <span key={stage} className="stage-pill" style={{ animationDelay: `${i * 0.22}s` }}>
          {stage}
        </span>
      ))}
    </div>
  )
}
