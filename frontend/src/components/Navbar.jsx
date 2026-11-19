import { useEffect, useState } from 'react';
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom';
import api from '../api';
import { clearSession, getUsername, isAdmin, isLoggedIn } from '../auth';

const Mark = () => (
  <span className="mark" aria-hidden="true">
    <svg viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
      <rect x="3" y="7" width="13" height="9" rx="1.5" /><path d="M16 10h3l2 3v3h-5" /><circle cx="7.5" cy="18" r="1.6" /><circle cx="17.5" cy="18" r="1.6" />
    </svg>
  </span>
);

const cls = ({ isActive }) => `nav-link${isActive ? ' active' : ''}`;

export default function Navbar() {
  const navigate = useNavigate();
  const location = useLocation();
  const loggedIn = isLoggedIn();
  const admin = isAdmin();
  const [open, setOpen] = useState(false);
  const [unread, setUnread] = useState(0);
  const [pending, setPending] = useState(0);
  const [msgs, setMsgs] = useState(0);
  const [pay, setPay] = useState(0);

  useEffect(() => setOpen(false), [location.pathname]);          // close the mobile menu after navigating

  useEffect(() => {
    if (!loggedIn) return undefined;
    const loadAlerts = () => api.get('notifications/unread-count/').then((r) => setUnread(r.data.count)).catch(() => {});
    const loadPending = () => admin && api.get('bookings/summary/').then((r) => setPending(r.data.counts.pending)).catch(() => {});
    const loadMsgs = () => api.get('conversations/unread-count/').then((r) => setMsgs(r.data.count)).catch(() => {});
    const loadPay = () => api.get('invoices/summary/').then((r) => setPay(admin ? r.data.to_verify + (r.data.refunds_due || 0) : r.data.due)).catch(() => {});
    const all = () => { loadAlerts(); loadPending(); loadMsgs(); loadPay(); };
    all();
    const t = setInterval(all, 30000);
    window.addEventListener('messages-changed', loadMsgs);      // the inbox tells us as soon as something is read or sent
    window.addEventListener('payments-changed', loadPay);
    return () => { clearInterval(t); window.removeEventListener('messages-changed', loadMsgs); window.removeEventListener('payments-changed', loadPay); };
  }, [loggedIn, admin, location.pathname]);

  const logout = () => {
    clearSession();
    setUnread(0); setPending(0); setMsgs(0); setPay(0);
    navigate('/');
  };

  return (
    <nav className="navbar" aria-label="Main">
      <Link to="/" className="logo"><Mark />Freight<span className="ai">AI</span></Link>

      <button type="button" className="nav-toggle" aria-expanded={open} aria-controls="nav-links"
              aria-label={open ? 'Close menu' : 'Open menu'} onClick={() => setOpen((o) => !o)}>
        {open ? '✕' : '☰'}
      </button>

      <div id="nav-links" className={`nav-links ${open ? 'open' : ''}`}>
        {loggedIn ? (
          <>
            <NavLink to="/dashboard" className={cls}>Dashboard</NavLink>
            {admin && (
              <NavLink to="/admin/bookings" className={cls}>
                Booking requests{pending > 0 && <span className="badge-count inline" aria-label={`${pending} waiting`}>{pending}</span>}
              </NavLink>
            )}
            {!admin && <NavLink to="/book" className={cls}>Book freight</NavLink>}
            {!admin && <NavLink to="/bookings" className={cls}>My bookings</NavLink>}
            <NavLink to="/shipments" className={cls}>Shipments</NavLink>
            <NavLink to={admin ? '/admin/payments' : '/payments'} className={cls}>
              Payments{pay > 0 && <span className="badge-count inline" aria-label={admin ? `${pay} to verify` : `${pay} to pay`}>{pay}</span>}
            </NavLink>
            <NavLink to={admin ? '/admin/inbox' : '/messages'} className={cls}>
              {admin ? 'Inbox' : 'Messages'}{msgs > 0 && <span className="badge-count inline" aria-label={`${msgs} unread messages`}>{msgs}</span>}
            </NavLink>
            <NavLink to="/notifications" className={cls} aria-label="Notifications">
              <span className="bell" aria-hidden="true">🔔</span><span className="sr-only-sm">Alerts</span>
              {unread > 0 && <span className="badge-count" aria-label={`${unread} unread notifications`}>{unread}</span>}
            </NavLink>
            <NavLink to="/about" className={cls}>About</NavLink>
            <span className="nav-user" title={admin ? 'Administrator' : 'Customer'}>
              {getUsername()}{admin ? ' (admin)' : ''}
              <button className="btn btn-primary btn-sm" style={{ marginTop: 0 }} onClick={logout}>Logout</button>
            </span>
          </>
        ) : (
          <>
            <NavLink to="/about" className={cls}>About</NavLink>
            <NavLink to="/login" className={cls}>Login</NavLink>
            <Link to="/register" className="btn btn-primary btn-sm" style={{ marginTop: 0 }}>Get started</Link>
          </>
        )}
      </div>
    </nav>
  );
}
