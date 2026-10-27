// Every status has a symbol and a word, so colour is never the only signal.
const MAP = {
  draft: ['Draft', 'info', '✎'],
  pending: ['Pending approval', 'warn', '◔'],
  approved: ['Approved', 'ok', '✔'],
  rejected: ['Rejected', 'bad', '✖'],
  cancelled: ['Cancelled', 'muted', '⊘'],
};

export default function StatusBadge({ status }) {
  const [label, tone, icon] = MAP[status] || [status, 'muted', '•'];
  return <span className={`sbadge ${tone}`}><span aria-hidden="true">{icon}</span> {label}</span>;
}
