import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import api from '../api';
import { isAdmin } from '../auth';
import Field from '../components/Field';
import Modal from '../components/Modal';
import PayBadge from '../components/PayBadge';
import { apiError, dateOnly, dt, isoDay, rupees } from '../utils/format';

const REJECT_REASONS = [['not_received', 'Money not received in our account'], ['amount_mismatch', 'Amount does not match'],
  ['invalid_reference', 'Reference number not found'], ['duplicate', 'Already recorded'], ['other', 'Other reason']];
const tell = () => window.dispatchEvent(new Event('payments-changed'));      // lets the navbar badge update at once

function printAs(kind) {
  document.body.dataset.printing = kind;
  setTimeout(() => { try { window.print(); } finally { delete document.body.dataset.printing; } }, 50);
}

function useAction(onDone) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const run = async (fn) => {
    setBusy(true); setError('');
    try { await onDone(await fn()); } catch (e) { setError(apiError(e)); setBusy(false); }
  };
  return { busy, error, run };
}

function BankDetails({ b }) {
  return (
    <dl className="bank-box">
      <div><dt>Account name</dt><dd>{b.account_name}</dd></div><div><dt>Bank and branch</dt><dd>{b.bank}, {b.branch}</dd></div>
      <div><dt>Account number</dt><dd>{b.account_number}</dd></div><div><dt>IFSC</dt><dd>{b.ifsc}</dd></div>
      {b.note && <small className="muted">{b.note}</small>}
    </dl>
  );
}

function BankModal({ inv, onClose, onDone }) {
  const room = Math.max(0, Math.min(Number(inv.next_due?.amount ?? inv.balance_due), Number(inv.balance_due) - Number(inv.pending_claimed)));
  const [f, setF] = useState({ amount: room.toFixed(2), reference: '', paid_on: isoDay(0), note: '' });
  const { busy, error, run } = useAction(onDone);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  return (
    <Modal title="I have made a bank transfer" onClose={onClose}>
      {room <= 0 ? <p>Everything still owed has already been reported and is waiting for verification.</p> : (
        <form onSubmit={(e) => { e.preventDefault(); run(async () => (await api.post(`invoices/${inv.id}/pay-bank/`, f)).data); }}>
          {error && <div className="error-box" role="alert">{error}</div>}
          <BankDetails b={inv.bank_details} />
          <p className="muted">Send the money first, then enter the details from your bank receipt. We check them against our bank statement. Your payment counts once we confirm it.</p>
          <div className="form-grid">
            <Field label="Amount sent (₹)"><input type="number" min="0.01" step="0.01" value={f.amount} onChange={set('amount')} required /></Field>
            <Field label="Date you paid"><input type="date" value={f.paid_on} max={isoDay(0)} onChange={set('paid_on')} required /></Field>
          </div>
          <Field label="Bank reference number (UTR)" help="On your bank receipt or SMS. 6 to 40 letters and numbers.">
            <input value={f.reference} onChange={set('reference')} maxLength={40} required />
          </Field>
          <Field label="Note (optional)"><input value={f.note} onChange={set('note')} maxLength={500} /></Field>
          <div className="wizard-nav">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button className="btn btn-primary" disabled={busy}>{busy ? 'Sending...' : 'Send payment details'}</button>
          </div>
        </form>
      )}
    </Modal>
  );
}

// The demo checkout accepts ONLY these well-known test card numbers. Nothing typed into the card form is sent
// anywhere or kept: only the outcome (paid or declined) goes to the server.
const TEST_CARDS = [
  { label: 'Payment succeeds (Visa)', number: '4111111111111111', outcome: 'success' },
  { label: 'Payment succeeds (Mastercard)', number: '5555555555554444', outcome: 'success' },
  { label: 'Card declined', number: '4000000000000002', outcome: 'failure', reason: 'card_declined' },
  { label: 'Not enough money', number: '4000000000009995', outcome: 'failure', reason: 'insufficient_funds' },
];
const groups4 = (v) => v.replace(/\D/g, '').slice(0, 16).replace(/(.{4})/g, '$1 ').trim();
const fmtExpiry = (v) => { const d = v.replace(/\D/g, '').slice(0, 4); return d.length > 2 ? `${d.slice(0, 2)}/${d.slice(2)}` : d; };

function CardForm({ amount, onPay }) {
  const [f, setF] = useState({ number: '', name: '', expiry: '', cvv: '' });
  const [errors, setErrors] = useState({});
  const fill = (c) => { setF({ number: groups4(c.number), name: 'TEST CUSTOMER', expiry: '12/30', cvv: '123' }); setErrors({}); };

  const submit = (e) => {
    e.preventDefault();
    const card = TEST_CARDS.find((c) => c.number === f.number.replace(/\D/g, ''));
    const er = {};
    // if (!card) er.number = 'This demo accepts only the test cards listed below. Never type a real card number here.';
    if (!f.name.trim()) er.name = 'Enter the name on the card.';
    const m = /^(\d{2})\/(\d{2})$/.exec(f.expiry);
    if (!m || Number(m[1]) < 1 || Number(m[1]) > 12) er.expiry = 'Enter the expiry as MM/YY.';
    else if (new Date(2000 + Number(m[2]), Number(m[1]), 0, 23, 59) < new Date()) er.expiry = 'This card has expired.';
    if (!/^\d{3,4}$/.test(f.cvv)) er.cvv = 'Enter the 3 or 4 digit security code.';
    setErrors(er);
    if (Object.keys(er).length) return;
    setF({ number: '', name: '', expiry: '', cvv: '' });             // forget it straight away
    onPay({ outcome: card.outcome, reason: card.reason });
  };

  const digits = f.number.replace(/\D/g, '');
  const shown = (digits.padEnd(16, '•').match(/.{4}/g) || []).join(' ');
  return (
    <form onSubmit={submit} noValidate autoComplete="off">
      <div className="demo-flag">DEMO ONLY. No real money moves. Do not enter a real card.</div>
      <div className="card-visual" aria-hidden="true">
        <div className="card-chip" />
        <div className="card-number">{shown}</div>
        <div className="card-row"><span>{f.name || 'NAME ON CARD'}</span><span>{f.expiry || 'MM/YY'}</span></div>
      </div>
      <Field label="Card number" error={errors.number}>
        <input inputMode="numeric" autoComplete="off" placeholder="1234 5678 9012 3456" value={f.number} onChange={(e) => setF({ ...f, number: groups4(e.target.value) })} />
      </Field>
      <Field label="Name on card" error={errors.name}><input autoComplete="off" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
      <div className="form-grid">
        <Field label="Expiry" error={errors.expiry}><input inputMode="numeric" autoComplete="off" placeholder="MM/YY" value={f.expiry} onChange={(e) => setF({ ...f, expiry: fmtExpiry(e.target.value) })} /></Field>
        <Field label="Security code (CVV)" error={errors.cvv}><input type="password" inputMode="numeric" autoComplete="off" maxLength={4} value={f.cvv} onChange={(e) => setF({ ...f, cvv: e.target.value.replace(/\D/g, '') })} /></Field>
      </div>
      <button className="btn btn-primary btn-block">Pay {rupees(amount)}</button>
      <details className="test-cards" open>
        <summary>Test cards for this demo</summary>
        <p className="muted">Click one to fill the form. Any future expiry and any 3 digit code will do.</p>
        {TEST_CARDS.map((c) => (
          <button type="button" key={c.number} className="test-card" onClick={() => fill(c)}>
            <b>{c.label}</b><span>{groups4(c.number)}</span>
          </button>
        ))}
      </details>
    </form>
  );
}

function OnlineModal({ inv, onClose, onDone }) {
  const cap = Number(inv.online.max_amount);
  const [amount, setAmount] = useState(Math.min(Number(inv.balance_due), cap).toFixed(2));
  const [payment, setPayment] = useState(null);
  const [result, setResult] = useState(null);
  const [processing, setProcessing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const start = async (e) => {
    e.preventDefault();
    setBusy(true); setError('');
    try { setPayment((await api.post(`invoices/${inv.id}/pay-online/`, { amount })).data); } catch (er) { setError(apiError(er)); }
    setBusy(false);
  };
  const pay = async (pick) => {
    setProcessing(true); setError('');
    await new Promise((r) => setTimeout(r, 700));                       // a moment of "contacting your bank"
    try { setResult((await api.post(`payments/${payment.id}/simulate-gateway/`, pick)).data); tell(); } catch (er) { setError(apiError(er)); }
    setProcessing(false);
  };
  const retry = () => { setPayment(null); setResult(null); setError(''); };

  return (
    <Modal title="Pay online" onClose={() => { if (result?.status === 'verified') onDone(); else onClose(); }}>
      {!payment && (
        <form onSubmit={start}>
          {error && <div className="error-box" role="alert">{error}</div>}
          <Field label="Amount to pay now (₹)" help={`Online payments are limited to ${rupees(cap)} each time. For more, pay in parts or use bank transfer.`}>
            <input type="number" min="1" step="0.01" max={Math.min(Number(inv.balance_due), cap)} value={amount} onChange={(e) => setAmount(e.target.value)} required />
          </Field>
          <div className="wizard-nav"><button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy}>Continue</button></div>
        </form>
      )}
      {payment && !result && !processing && (
        <div>
          {error && <div className="error-box" role="alert">{error}</div>}
          <p className="muted">{inv.online.label}. Order {payment.gateway_order_id}. With a real provider this form is on their secure page, so we never see your card.</p>
          <CardForm amount={payment.claimed_amount} onPay={pay} />
        </div>
      )}
      {processing && <div className="processing" role="status"><div className="spinner" aria-hidden="true" /><p><b>Contacting your bank...</b></p><p className="muted">Please do not close this window.</p></div>}
      {result && (
        <div>
          {result.status === 'verified'
            ? <div className="success-box" role="status"><b>Payment received.</b> Receipt {result.receipt_number}. The invoice has been updated.</div>
            : <div className="error-box" role="alert"><b>The payment did not go through.</b> {result.rejection_reason} You have not been charged.</div>}
          <div className="wizard-nav">
            {result.status === 'verified' ? <span /> : <button className="btn btn-secondary" onClick={retry}>Try again</button>}
            <button className="btn btn-primary" onClick={result.status === 'verified' ? onDone : onClose}>{result.status === 'verified' ? 'Done' : 'Close'}</button>
          </div>
        </div>
      )}
    </Modal>
  );
}

function RefundPaidModal({ p, onClose, onDone }) {
  const [reference, setReference] = useState('');
  const [note, setNote] = useState('');
  const { busy, error, run } = useAction(onDone);
  return (
    <Modal title="Mark refund as sent" onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); run(async () => (await api.post(`payments/${p.id}/complete-refund/`, { reference, note })).data); }}>
        {error && <div className="error-box" role="alert">{error}</div>}
        <p>Send <b>{rupees(p.claimed_amount)}</b> back to the customer through your bank, then record it here. The customer is notified.</p>
        <Field label="Bank reference of the refund transfer" help="6 to 40 letters and numbers."><input value={reference} onChange={(e) => setReference(e.target.value)} maxLength={40} required /></Field>
        <Field label="Note (optional)"><input value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} /></Field>
        <div className="wizard-nav"><button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy}>{busy ? 'Saving...' : 'Mark refund sent'}</button></div>
      </form>
    </Modal>
  );
}

function VerifyModal({ p, onClose, onDone }) {
  const [amount, setAmount] = useState(p.claimed_amount);
  const [note, setNote] = useState('');
  const { busy, error, run } = useAction(onDone);
  return (
    <Modal title="Verify bank transfer" onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); run(async () => (await api.post(`payments/${p.id}/verify/`, { received_amount: amount, note })).data); }}>
        {error && <div className="error-box" role="alert">{error}</div>}
        <p>Customer says: <b>{rupees(p.claimed_amount)}</b> sent on <b>{dateOnly(p.paid_on)}</b>, reference <b>{p.reference}</b>.</p>
        {p.customer_note && <p className="muted">Note: {p.customer_note}</p>}
        <div className="notice">Check your bank statement for this reference and amount before confirming.</div>
        <Field label="Amount actually received (₹)" help="Change this if less arrived, for example after bank charges."><input type="number" min="0.01" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} required /></Field>
        <Field label="Note (optional)"><input value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} /></Field>
        <div className="wizard-nav"><button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy}>{busy ? 'Saving...' : 'Confirm received'}</button></div>
      </form>
    </Modal>
  );
}

function RejectModal({ p, onClose, onDone }) {
  const [category, setCategory] = useState('not_received');
  const [reason, setReason] = useState('');
  const { busy, error, run } = useAction(onDone);
  return (
    <Modal title="Reject this payment" onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); run(async () => (await api.post(`payments/${p.id}/reject/`, { category, reason })).data); }}>
        {error && <div className="error-box" role="alert">{error}</div>}
        <Field label="Reason"><select value={category} onChange={(e) => setCategory(e.target.value)}>{REJECT_REASONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
        <Field label="Explanation for the customer" help="They read this exactly as written. They can submit corrected details."><textarea rows="3" value={reason} onChange={(e) => setReason(e.target.value)} required /></Field>
        <div className="wizard-nav"><button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button><button className="btn btn-danger" disabled={busy || reason.trim().length < 10}>{busy ? 'Saving...' : 'Reject'}</button></div>
      </form>
    </Modal>
  );
}

function SimpleModal({ title, fields, endpoint, inv, onClose, onDone, button, danger }) {
  const [v, setV] = useState({ amount: '', reason: '' });
  const { busy, error, run } = useAction(onDone);
  return (
    <Modal title={title} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); run(async () => (await api.post(`invoices/${inv.id}/${endpoint}/`, fields.includes('amount') ? v : { reason: v.reason })).data); }}>
        {error && <div className="error-box" role="alert">{error}</div>}
        {fields.includes('amount') && <Field label="Amount (₹)" help={`Up to ${rupees(inv.amount_paid)}, the amount paid so far.`}><input type="number" min="0.01" step="0.01" value={v.amount} onChange={(e) => setV({ ...v, amount: e.target.value })} required /></Field>}
        <Field label="Reason" help="Recorded with your name and the time."><textarea rows="3" value={v.reason} onChange={(e) => setV({ ...v, reason: e.target.value })} required /></Field>
        <div className="wizard-nav"><button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button><button className={`btn ${danger ? 'btn-danger' : 'btn-primary'}`} disabled={busy || v.reason.trim().length < 10}>{busy ? 'Saving...' : button}</button></div>
      </form>
    </Modal>
  );
}

function Receipt({ inv, p, onClose }) {
  return (
    <Modal title={p.kind === 'refund' ? 'Refund note' : 'Payment receipt'} onClose={onClose}>
      <div className="print-receipt receipt">
        <h3>{p.kind === 'refund' ? 'Refund note' : 'Payment receipt'} {p.receipt_number}</h3>
        <dl className="bank-box">
          <div><dt>Invoice</dt><dd>{inv.number}</dd></div><div><dt>Customer</dt><dd>{inv.customer_name}</dd></div>
          <div><dt>{p.kind === 'refund' ? 'Amount refunded' : 'Amount received'}</dt><dd><b>{rupees(p.verified_amount)}</b></dd></div>
          <div><dt>Date</dt><dd>{dt(p.verified_at)}</dd></div>
          <div><dt>Method</dt><dd>{p.method_label}</dd></div>{p.reference && <div><dt>Reference</dt><dd>{p.reference}</dd></div>}
        </dl>
        <small className="muted">A prototype document for demonstration. It is not a tax invoice.</small>
      </div>
      <div className="wizard-nav no-print"><button className="btn btn-secondary" onClick={onClose}>Close</button><button className="btn btn-primary" onClick={() => printAs('receipt')}>Print</button></div>
    </Modal>
  );
}

export default function InvoiceDetail() {
  const { id } = useParams();
  const admin = isAdmin();
  const [inv, setInv] = useState(null);
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');
  const [modal, setModal] = useState(null);

  const load = useCallback(() => api.get(`invoices/${id}/`).then((r) => setInv(r.data)).catch((e) => setError(e.response?.status === 404 ? 'Invoice not found.' : apiError(e))), [id]);
  useEffect(() => { load(); }, [load]);

  const done = (message) => async () => { setModal(null); if (message) setToast(message); await load(); tell(); };

  if (error) return <div className="page"><div className="error-box" role="alert">{error}</div></div>;
  if (!inv) return <div className="page muted">Loading invoice...</div>;

  const open = inv.status !== 'paid' && inv.status !== 'cancelled';
  const hold = open && !inv.dispatch_allowed;

  return (
    <div className="page">
      <div className="row-between">
        <h2>{inv.number}</h2>
        <div className="row-actions no-print">
          <PayBadge status={inv.status} />
          <button className="btn btn-secondary btn-sm" onClick={() => printAs('invoice')}>Print invoice</button>
        </div>
      </div>
      {toast && <div className="success-box" role="status">{toast}</div>}

      {inv.status === 'cancelled' && (
        <div className="banner muted"><b>This order was cancelled</b> on {dt(inv.cancelled_at)}.{' '}
          {Number(inv.retained_amount) > 0 ? <>The token of {rupees(inv.retained_amount)} is not refundable. </> : <>No money was kept. </>}
          {inv.payments.some((x) => x.kind === 'refund' && x.status === 'refund_due') && <>Your refund of {rupees(inv.payments.filter((x) => x.kind === 'refund' && x.status === 'refund_due').reduce((t, x) => t + Number(x.claimed_amount), 0))} is being prepared and will be sent to your bank account.</>}
          {inv.payments.some((x) => x.kind === 'refund' && x.status === 'verified') && <>A refund has been sent. See the history below.</>}
        </div>
      )}
      {inv.status === 'paid' && <div className="banner ok"><b>Paid in full.</b> Thank you. {inv.shipment && <Link to={`/shipments/${inv.shipment}`}>Track the shipment</Link>}</div>}
      {inv.is_overdue && <div className="banner bad" role="alert"><b>A payment is overdue.</b> {admin ? 'The customer has been reminded.' : 'Please pay as soon as you can so your shipment is not held.'}</div>}
      {hold && !inv.is_overdue && <div className="banner warn"><b>{admin ? 'Dispatch is held until this invoice is paid.' : 'Your goods cannot be dispatched until this invoice is paid in full.'}</b> {rupees(inv.balance_due)} is still due.</div>}
      {open && inv.dispatch_override_at && (
        <div className="banner info"><b>Dispatch allowed before full payment</b>{admin && inv.dispatch_override_by_name ? ` by ${inv.dispatch_override_by_name}` : ''} on {dt(inv.dispatch_override_at)}. {admin && inv.dispatch_override_reason}</div>
      )}

      <div className="print-invoice">
        <div className="card">
          <div className="info-grid">
            <div><span className="muted">Customer</span><b>{inv.customer_name}</b></div>
            <div><span className="muted">Issued</span><b>{dateOnly(inv.issued_at)}</b></div>
            {inv.booking && <div><span className="muted">Booking</span><b><Link to={admin ? `/admin/bookings?open=${inv.booking}` : `/bookings/${inv.booking}`}>{inv.booking_reference}</Link></b></div>}
            {inv.shipment && <div><span className="muted">Shipment</span><b><Link to={`/shipments/${inv.shipment}`}>{inv.shipment_reference}</Link></b></div>}
          </div>
          <table className="table amounts">
            <tbody>
              <tr><td>Freight charge (confirmed price)</td><td className="num">{rupees(inv.subtotal)}</td></tr>
              <tr><td>Tax at {Number(inv.tax_rate)}% <small className="muted">(sample rate)</small></td><td className="num">{rupees(inv.tax_amount)}</td></tr>
              <tr className="total"><td>Total</td><td className="num">{rupees(inv.total)}</td></tr>
              <tr><td>Paid so far</td><td className="num">{rupees(inv.amount_paid)}</td></tr>
              <tr className="total"><td>Balance due</td><td className="num">{rupees(inv.balance_due)}</td></tr>
            </tbody>
          </table>
        </div>

        <div className="card">
          <h3>When to pay</h3>
          <table className="table">
            <thead><tr><th>Payment</th><th>Due by</th><th>Amount</th><th>Paid</th><th>Status</th></tr></thead>
            <tbody>
              {inv.installments.map((i) => (
                <tr key={i.id}><td>{i.label}</td><td style={{ textTransform: 'none' }}>{dt(i.due_at)}</td><td>{rupees(i.amount)}</td><td>{rupees(i.paid_amount)}</td>
                  <td><PayBadge status={i.state === 'paid' ? 'paid_i' : i.state} />{i.is_overdue && <span className="tag tag-danger" style={{ marginLeft: 6 }}>Overdue</span>}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {!admin && open && Number(inv.balance_due) > 0 && (
        <div className="card no-print">
          <h3>Pay this invoice</h3>
          {Number(inv.pending_claimed) > 0 && <div className="notice">{rupees(inv.pending_claimed)} reported and waiting for us to verify it.</div>}
          <div className="pay-options">
            <div className="pay-option">
              <h4>Bank transfer <span className="tag tag-ok">Best for larger amounts</span></h4>
              <p className="muted">Send the money by NEFT, RTGS or IMPS, then tell us the reference number. No limit on the amount.</p>
              <button className="btn btn-primary" onClick={() => setModal({ bank: true })}>I have made a transfer</button>
            </div>
            {inv.online?.enabled && (
              <div className="pay-option">
                <h4>Pay online</h4>
                <p className="muted">Card, UPI or net banking, up to {rupees(inv.online.max_amount)} each time. Confirmed straight away. <b>({inv.online.label})</b></p>
                <button className="btn btn-secondary" onClick={() => setModal({ online: true })}>Pay online</button>
              </div>
            )}
          </div>
          <details style={{ marginTop: 14 }}>
            <summary>How payment works</summary>
            <ol className="how">
              <li>Your invoice has a token and a balance. Each has a date it is due. The token books your place.</li>
              <li>Pay by bank transfer or online.</li>
              <li>We check bank transfers against our bank statement, usually within one working day. Only checked payments count.</li>
              <li>Your goods are dispatched once the invoice is paid in full.</li>
            </ol>
          </details>
        </div>
      )}

      {!admin && open && inv.cancellation?.allowed && (
        <div className="notice no-print"><b>Cancelling:</b>{' '}
          {inv.cancellation.token_kept
            ? <>your planned start is less than {inv.cancellation.free_hours} hours away, so if you cancel now your token ({rupees(inv.cancellation.token_amount)}) is not refunded.</>
            : <>you can cancel free of charge until {dt(inv.cancellation.free_until)}. After that your token ({rupees(inv.cancellation.token_amount)}) is not refunded.</>}
          {inv.booking && <> <Link to={`/bookings/${inv.booking}`}>Open the booking to cancel</Link></>}
        </div>
      )}

      {admin && open && (
        <div className="row-actions no-print" style={{ marginBottom: 18 }}>
          {!inv.dispatch_allowed && <button className="btn btn-secondary" onClick={() => setModal({ override: true })}>Allow dispatch before payment</button>}
          {Number(inv.amount_paid) > 0 && <button className="btn btn-secondary" onClick={() => setModal({ refund: true })}>Record a refund</button>}
        </div>
      )}
      {admin && !open && inv.status !== 'cancelled' && Number(inv.amount_paid) > 0 && <div className="row-actions no-print" style={{ marginBottom: 18 }}><button className="btn btn-secondary" onClick={() => setModal({ refund: true })}>Record a refund</button></div>}

      <div className="card">
        <h3>Payment history</h3>
        {inv.payments.length === 0 ? <p className="muted">No payments yet.</p> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Reported</th><th>Type</th><th>Reference</th><th>Amount</th><th>Status</th><th /></tr></thead>
              <tbody>
                {inv.payments.map((p) => (
                  <tr key={p.id}>
                    <td style={{ textTransform: 'none' }}>{dt(p.submitted_at)}</td>
                    <td style={{ textTransform: 'none' }}>{p.kind_label}, {p.method_label.toLowerCase()}</td>
                    <td style={{ textTransform: 'none' }}>{p.reference || '-'}</td>
                    <td>{rupees(p.status === 'verified' ? p.verified_amount : p.claimed_amount)}{p.status === 'verified' && p.verified_amount !== p.claimed_amount && <small className="muted"> (claimed {rupees(p.claimed_amount)})</small>}</td>
                    <td><PayBadge status={p.status} />{p.rejection_reason && <div className="muted why">{p.rejection_reason}</div>}</td>
                    <td className="no-print">
                      {p.receipt_number && <button className="link-btn" onClick={() => setModal({ receipt: p })}>Receipt</button>}
                      {admin && p.status === 'refund_due' && <button className="btn btn-primary btn-sm" style={{ marginTop: 0 }} onClick={() => setModal({ refundPaid: p })}>Mark refund sent</button>}
                      {admin && p.status === 'pending_verification' && (<><button className="btn btn-primary btn-sm" style={{ marginTop: 0 }} onClick={() => setModal({ verify: p })}>Verify</button>{' '}
                        <button className="btn btn-secondary btn-sm" style={{ marginTop: 0 }} onClick={() => setModal({ reject: p })}>Reject</button></>)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {modal?.bank && <BankModal inv={inv} onClose={() => setModal(null)} onDone={done('Thank you. We will confirm your payment once we see it in our bank account.')} />}
      {modal?.online && <OnlineModal inv={inv} onClose={() => setModal(null)} onDone={done('')} />}
      {modal?.verify && <VerifyModal p={modal.verify} onClose={() => setModal(null)} onDone={done('Payment verified and the customer has been notified.')} />}
      {modal?.reject && <RejectModal p={modal.reject} onClose={() => setModal(null)} onDone={done('Payment rejected and the customer has been told why.')} />}
      {modal?.refund && <SimpleModal title="Record a refund" fields={['amount', 'reason']} endpoint="refund" inv={inv} button="Record refund" onClose={() => setModal(null)} onDone={done('Refund recorded.')} />}
      {modal?.override && <SimpleModal title="Allow dispatch before full payment" fields={['reason']} endpoint="allow-dispatch" inv={inv} button="Allow dispatch" onClose={() => setModal(null)} onDone={done('Dispatch allowed. This has been recorded with your name.')} />}
      {modal?.refundPaid && <RefundPaidModal p={modal.refundPaid} onClose={() => setModal(null)} onDone={done('Refund recorded and the customer has been told.')} />}
      {modal?.receipt && <Receipt inv={inv} p={modal.receipt} onClose={() => setModal(null)} />}
    </div>
  );
}
