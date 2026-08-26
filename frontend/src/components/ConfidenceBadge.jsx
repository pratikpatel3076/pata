export default function ConfidenceBadge({ level, confidence }) {
  return (
    <span className={`confidence ${level}`}>
      <span className="dot" />
      {level} · {confidence}%
    </span>
  )
}
