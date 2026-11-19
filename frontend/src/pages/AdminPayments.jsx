import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../api';
import PayBadge from '../components/PayBadge';
import useSessionState from '../hooks/useSessionState';
import { apiError, dateOnly, dt, rupees } from '../utils/format';

const TABS = [['verify', 'To verify'], ['refunds', 'Refunds to pay'], ['open', 'Open invoices'], ['overdue', 'Overdue'], ['all', 'All invoices']];

export default function AdminPayments() {
  const [tab, setTab] = useSessionState('adminpayments-tab', 'verify');
  const [q, setQ] = useSessionState('adminpayments-search', '');
  const [rows, setRows] = useState(null);
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    try {
      setSummary((await api.get('invoices/summary/')).data);
      if (tab === 'verify' || tab === 'refunds') setRows((await api.get('payments/', { params: { status: tab === 'verify' ? 'pending_verification' : 'refund_due' } })).data);
      else setRows((await api.get('invoices/', { params: { q: q || undefined, overdue: tab === 'overdue' ? 1 : undefined, status: tab === 'open' ? 'issued' : undefined } })).data);
      setError('');
    } catch (e) { setError(apiError(e)); }
  }, [tab, q]);
  useEffect(() => { setRows(null); const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);

  const shown = rows && tab === 'open' ? rows.filter((i) => i.status !== 'paid') : rows;

  return (
    <div className="page">
      <div className="row-between"><h2>Payments</h2></div>
      {error && <div className="error-box" role="alert">{error}</div>}

      {summary && (
        <div className="stat-grid">
          <div className={`stat ${summary.to_verify ? 'danger' : ''}`}><div className="stat-value">{summary.to_verify}</div><div className="stat-label">Bank transfers to verify</div></div>
          <div className="stat"><div className="stat-value">{rupees(summary.outstanding)}</div><div className="stat-label">Outstanding on {summary.open_invoices} open invoices</div></div>
          <div className={`stat ${summary.refunds_due ? 'danger' : ''}`}><div className="stat-value">{summary.refunds_due}</div><div className="stat-label">Refunds waiting to be sent</div></div>
          <div className={`stat ${summary.overdue ? 'danger' : ''}`}><div className="stat-value">{summary.overdue}</div><div className="stat-label">Invoices with an overdue payment</div></div>
        </div>
      )}

      <div className="tabs" role="tablist">
        {TABS.map(([key, label]) => <button key={key} role="tab" aria-selected={tab === key} className={tab === key ? 'on' : ''} onClick={() => setTab(key)}>{label}</button>)}
      </div>
      {tab !== 'verify' && tab !== 'refunds' && <input className="search" placeholder="Search by invoice number or customer" aria-label="Search invoices" value={q} onChange={(e) => setQ(e.target.value)} style={{ marginBottom: 16, width: '100%', maxWidth: 420 }} />}

      {shown === null && !error && <p className="muted">Loading...</p>}
      {shown?.length === 0 && <div className="card empty"><p>{tab === 'verify' ? 'No bank transfers are waiting for verification.' : tab === 'refunds' ? 'No refunds are waiting to be sent.' : 'Nothing matches.'}</p></div>}

      {shown?.length > 0 && tab === 'verify' && (
        <div className="card table-wrap">
          <table className="table">
            <thead><tr><th>Reported</th><th>Customer</th><th>Invoice</th><th>Amount</th><th>Bank reference</th><th>Paid on</th><th /></tr></thead>
            <tbody>
              {shown.map((p) => (
                <tr key={p.id}>
                  <td style={{ textTransform: 'none' }}>{dt(p.submitted_at)}</td><td>{p.customer_name}</td>
                  <td><Link to={`/payments/${p.invoice}`}>{p.invoice_number}</Link></td>
                  <td><b>{rupees(p.claimed_amount)}</b></td><td style={{ textTransform: 'none' }}>{p.reference}</td><td>{dateOnly(p.paid_on)}</td>
                  <td><Link className="btn btn-primary btn-sm" style={{ marginTop: 0 }} to={`/payments/${p.invoice}`}>Review</Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {shown?.length > 0 && tab === 'refunds' && (
        <div className="card table-wrap">
          <table className="table">
            <thead><tr><th>Created</th><th>Customer</th><th>Invoice</th><th>Refund amount</th><th /></tr></thead>
            <tbody>
              {shown.map((p) => (
                <tr key={p.id}>
                  <td style={{ textTransform: 'none' }}>{dt(p.submitted_at)}</td><td>{p.customer_name}</td>
                  <td><Link to={`/payments/${p.invoice}`}>{p.invoice_number}</Link></td><td><b>{rupees(p.claimed_amount)}</b></td>
                  <td><Link className="btn btn-primary btn-sm" style={{ marginTop: 0 }} to={`/payments/${p.invoice}`}>Send refund</Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {shown?.length > 0 && tab !== 'verify' && tab !== 'refunds' && (
        <div className="card table-wrap">
          <table className="table">
            <thead><tr><th>Invoice</th><th>Customer</th><th>For</th><th>Total</th><th>Paid</th><th>Balance</th><th>Status</th></tr></thead>
            <tbody>
              {shown.map((i) => (
                <tr key={i.id}>
                  <td><Link to={`/payments/${i.id}`}>{i.number}</Link></td><td>{i.customer_name}</td>
                  <td style={{ textTransform: 'none' }}>{i.shipment_reference || i.booking_reference}</td>
                  <td>{rupees(i.total)}</td><td>{rupees(i.amount_paid)}</td><td><b>{rupees(i.balance_due)}</b></td>
                  <td><PayBadge status={i.status} /> {i.is_overdue && <span className="tag tag-danger">Overdue</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
