import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import api from '../api';
import { clearSession, getUsername, isAdmin, isLoggedIn } from '../auth';

export default function Navbar() {
  const navigate = useNavigate();
  const location = useLocation();
  const loggedIn = isLoggedIn();
  const admin = isAdmin();
  const [unread, setUnread] = useState(0);

  useEffect(() => {
    if (!loggedIn) return undefined;
    const load = () =>
      api.get('notifications/unread-count/').then((r) => setUnread(r.data.count)).catch(() => {});
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, [loggedIn, location.pathname]);

  const logout = () => {
    clearSession();
    setUnread(0);
    navigate('/');
  };

  return (
    <nav className="navbar">
      <Link to="/" className="logo">Freight<span>AI</span></Link>
      <div className="nav-links">
        {loggedIn ? (
          <>
            <Link to="/dashboard">Dashboard</Link>
            <Link to="/shipments">Shipments</Link>
            {!admin && <Link to="/bookings">My bookings</Link>}
            {!admin && <Link to="/book">Book freight</Link>}
            <Link to="/notifications" className="bell" aria-label="Notifications">
              🔔{unread > 0 && <span className="badge-count">{unread}</span>}
            </Link>
            <span className="muted" title={admin ? 'Administrator' : 'Customer'}>
              {getUsername()}{admin ? ' (admin)' : ''}
            </span>
            <button className="btn btn-primary" onClick={logout}>Logout</button>
          </>
        ) : (
          <>
            <Link to="/login">Login</Link>
            <Link to="/register" className="btn btn-primary">Get started</Link>
          </>
        )}
      </div>
    </nav>
  );
}
