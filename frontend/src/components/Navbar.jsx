import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import api from "../api";
import { clearSession, getUsername, isAdmin, isLoggedIn } from "../auth";

export default function Navbar() {
  const navigate = useNavigate();
  const location = useLocation();
  const loggedIn = isLoggedIn();
  const admin = isAdmin();
  const [unread, setUnread] = useState(0);
  const [pending, setPending] = useState(0);
  const [msgs, setMsgs] = useState(0);

  useEffect(() => {
    if (!loggedIn) return undefined;
    const load = () =>
      api
        .get("notifications/unread-count/")
        .then((r) => setUnread(r.data.count))
        .catch(() => {});
    const loadPending = () =>
      admin &&
      api
        .get("bookings/summary/")
        .then((r) => setPending(r.data.counts.pending))
        .catch(() => {});
    const loadMsgs = () =>
      api
        .get("conversations/unread-count/")
        .then((r) => setMsgs(r.data.count))
        .catch(() => {});
    load();
    loadPending();
    loadMsgs();
    const t = setInterval(() => {
      load();
      loadPending();
      loadMsgs();
    }, 30000);
    window.addEventListener("messages-changed", loadMsgs); // the inbox tells us as soon as something is read or sent
    return () => {
      clearInterval(t);
      window.removeEventListener("messages-changed", loadMsgs);
    };
  }, [loggedIn, admin, location.pathname]);

  const logout = () => {
    clearSession();
    setUnread(0);
    navigate("/");
  };

  return (
    <nav className="navbar">
      <Link to="/" className="logo">
        Freight<span>AI</span>
      </Link>
      <div className="nav-links">
        {loggedIn ? (
          <>
            <Link to="/dashboard">Dashboard</Link>
            <Link to="/shipments">Shipments</Link>
            {admin && (
              <Link to="/admin/bookings">
                Booking requests
                {pending > 0 && (
                  <span className="badge-count inline">{pending}</span>
                )}
              </Link>
            )}
            {!admin && <Link to="/bookings">My bookings</Link>}
            {!admin && <Link to="/book">Book freight</Link>}
            <Link to={admin ? "/admin/inbox" : "/messages"}>
              {admin ? "Inbox" : "Messages"}
              {msgs > 0 && (
                <span
                  className="badge-count inline"
                  aria-label={`${msgs} unread messages`}
                >
                  {msgs}
                </span>
              )}
            </Link>
            <Link
              to="/notifications"
              className="bell"
              aria-label="Notifications"
            >
              🔔{unread > 0 && <span className="badge-count">{unread}</span>}
            </Link>
            <span
              className="muted"
              title={admin ? "Administrator" : "Customer"}
            >
              {getUsername()}
              {admin ? " (admin)" : ""}
            </span>
            <button className="btn btn-primary" onClick={logout}>
              Logout
            </button>
          </>
        ) : (
          <>
            <Link to="/login">Login</Link>
            <Link to="/register" className="btn btn-primary">
              Get started
            </Link>
          </>
        )}
      </div>
    </nav>
  );
}
