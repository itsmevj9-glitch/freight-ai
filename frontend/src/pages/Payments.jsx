import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../api';
import PayBadge from '../components/PayBadge';
import useSessionState from '../hooks/useSessionState';
import { apiError, dateOnly, rupees } from '../utils/format';

const TABS = [['', 'All'], ['open', 'To pay'], ['paid', 'Paid']];

export default function Payments() {
  const [items, setItems] = useState(null);
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState('');
  const [tab, setTab] = useSessionState('payments-tab', '');

  useEffect(() => {
    api.get('invoices/').then((r) => setItems(r.data)).catch((e) => setError(apiError(e)));
    api.get('invoices/summary/').then((r) => setSummary(r.data)).catch(() => {});
  }, []);

  if (error) return <div className="page"><div className="error-box" role="alert">{error}</div></div>;
  if (!items) return <div className="page muted">Loading your invoices...</div>;

  const shown = items.filter((i) => !tab || (tab === 'paid' ? i.status === 'paid' : i.status !== 'paid'));

  return (
    <div className="page">
      <div className="row-between"><h2>Payments</h2></div>

      {summary && summary.due > 0 && (
        <div className={`banner ${summary.overdue ? 'bad' : 'warn'}`}>
          <b>{summary.due} invoice{summary.due > 1 ? 's' : ''} to pay, {rupees(summary.outstanding)} in total.</b>
          {summary.overdue > 0 && <> {summary.overdue} overdue. Your shipment cannot be dispatched until its invoice is paid.</>}
        </div>
      )}

      <div className="tabs" role="tablist">
        {TABS.map(([key, label]) => (
          <button key={label} role="tab" aria-selected={tab === key} className={tab === key ? 'on' : ''} onClick={() => setTab(key)}>{label}</button>
        ))}
      </div>

      {shown.length === 0 ? (
        <div className="card empty"><p>{items.length === 0 ? 'No invoices yet. An invoice is issued when a booking request is approved.' : 'Nothing in this list.'}</p></div>
      ) : (
        <div className="card table-wrap">
          <table className="table">
            <thead><tr><th>Invoice</th><th>For</th><th>Total</th><th>Paid</th><th>Balance</th><th>Next payment</th><th>Status</th></tr></thead>
            <tbody>
              {shown.map((i) => (
                <tr key={i.id}>
                  <td><Link to={`/payments/${i.id}`}>{i.number}</Link></td>
                  <td style={{ textTransform: 'none' }}>{i.shipment_reference || i.booking_reference}</td>
                  <td>{rupees(i.total)}</td>
                  <td>{rupees(i.amount_paid)}</td>
                  <td><b>{rupees(i.balance_due)}</b></td>
                  <td style={{ textTransform: 'none' }}>{i.next_due ? <>{rupees(i.next_due.amount)}, {dateOnly(i.next_due.due_at)} {i.next_due.is_overdue && <span className="tag tag-danger">Overdue</span>}</> : '-'}</td>
                  <td><PayBadge status={i.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
