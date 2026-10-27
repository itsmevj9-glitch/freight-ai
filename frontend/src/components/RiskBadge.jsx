export default function RiskBadge({ p }) {
  if (!p) return <span className="muted">n/a</span>;
  return (
    <span className={`tag risk-${p.risk_level}`}>
      {Math.round(p.delay_probability * 100)}% · {p.risk_level}
    </span>
  );
}
