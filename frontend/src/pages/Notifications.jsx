import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api from "../api";
import { isAdmin } from "../auth";

export default function Notifications() {
  const [items, setItems] = useState(null);
  const admin = isAdmin();

  const load = () =>
    api
      .get("notifications/")
      .then((r) => setItems(r.data))
      .catch(() => setItems([]));
  useEffect(() => {
    load();
  }, []);

  const markRead = async (id) => {
    await api.post(`notifications/${id}/read/`);
    load();
  };
  const markAll = async () => {
    await api.post("notifications/read-all/");
    load();
  };

  // Where each notification leads: the conversation, else the shipment, else the booking
  const target = (n) => {
    if (n.conversation)
      return admin
        ? `/admin/inbox/${n.conversation}`
        : `/messages/${n.conversation}`;
    if (n.shipment) return `/shipments/${n.shipment}`;
    if (n.booking)
      return admin
        ? `/admin/bookings?open=${n.booking}`
        : `/bookings/${n.booking}`;
    return null;
  };

  return (
    <div className="page">
      <div className="row-between">
        <h2>Notifications</h2>
        <button className="btn btn-primary" onClick={markAll}>
          Mark all read
        </button>
      </div>

      <div className="card">
        {items === null && <p className="muted">Loading...</p>}
        {items?.length === 0 && <p className="muted">No notifications.</p>}
        {items?.map((n) => (
          <div key={n.id} className={`notif ${n.is_read ? "" : "unread"}`}>
            <div>
              <div>{n.message}</div>
              <small className="muted">
                {new Date(n.created_at).toLocaleString()}
              </small>
            </div>
            <div className="notif-actions">
              {target(n) && <Link to={target(n)}>View</Link>}
              {!n.is_read && (
                <button className="link-btn" onClick={() => markRead(n.id)}>
                  Mark read
                </button>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
