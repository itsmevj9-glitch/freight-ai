// Invoice and payment statuses. Always a symbol and a word, never colour alone.
const MAP = {
  issued: ['Unpaid', 'warn', '◔'], partially_paid: ['Partly paid', 'info', '◐'], paid: ['Paid', 'ok', '✔'], cancelled: ['Cancelled', 'muted', '⊘'],
  pending_verification: ['Waiting for verification', 'warn', '◔'], verified: ['Verified', 'ok', '✔'], rejected: ['Rejected', 'bad', '✖'],
  failed: ['Failed', 'bad', '✖'], initiated: ['Started', 'info', '…'], refund_due: ['Refund to be paid', 'warn', '◔'],
  paid_i: ['Paid', 'ok', '✔'], partial: ['Part paid', 'info', '◐'], unpaid: ['Not paid', 'warn', '○'],
};
export default function PayBadge({ status }) {
  const [label, tone, icon] = MAP[status] || [status, 'muted', '•'];
  return <span className={`sbadge ${tone}`}><span aria-hidden="true">{icon}</span> {label}</span>;
}
