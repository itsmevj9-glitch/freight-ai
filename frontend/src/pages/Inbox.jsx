import { useCallback, useEffect, useRef, useState } from "react";
import {
  Link,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";
import api from "../api";
import useSessionState from "../hooks/useSessionState";
import { isAdmin } from "../auth";
import Field from "../components/Field";
import Modal from "../components/Modal";
import { apiError, chatTime, dateOnly, dayLabel } from "../utils/format";

const TOPICS = [
  ["booking", "A question about my booking"],
  ["cargo", "Cargo requirements or handling"],
  ["route_price", "Routes, prices or charges"],
  ["shipment_progress", "Where is my shipment?"],
  ["issue", "Report a problem"],
  ["delay", "A delay or a new arrival time"],
  ["general", "Something else"],
];

// Runs fn now, then every `ms`, but only while the tab is visible
function usePolling(fn, ms, deps) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    const tick = () => {
      if (document.visibilityState === "visible") ref.current();
    };
    tick();
    const t = setInterval(tick, ms);
    document.addEventListener("visibilitychange", tick);
    return () => {
      clearInterval(t);
      document.removeEventListener("visibilitychange", tick);
    };
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
}

function NewConversation({ prefill, onClose, onCreated }) {
  const [form, setForm] = useState({
    topic: prefill.topic || "general",
    subject: "",
    message: "",
    booking: prefill.booking || "",
    shipment: prefill.shipment || "",
  });
  const [bookings, setBookings] = useState([]);
  const [shipments, setShipments] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  useEffect(() => {
    api
      .get("bookings/")
      .then((r) => setBookings(r.data))
      .catch(() => {});
    api
      .get("shipments/")
      .then((r) => setShipments(r.data))
      .catch(() => {});
  }, []);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const body = {
        topic: form.topic,
        subject: form.subject,
        message: form.message,
      };
      if (form.booking) body.booking = Number(form.booking);
      if (form.shipment) body.shipment = Number(form.shipment);
      onCreated((await api.post("conversations/", body)).data);
    } catch (err) {
      setError(apiError(err));
      setBusy(false);
    }
  };

  return (
    <Modal title="New message to support" onClose={onClose}>
      <form onSubmit={submit}>
        {error && (
          <div className="error-box" role="alert">
            {error}
          </div>
        )}
        <Field label="What is it about?">
          <select value={form.topic} onChange={set("topic")}>
            {TOPICS.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </Field>
        <div className="form-grid">
          <Field label="About a booking (optional)">
            <select value={form.booking} onChange={set("booking")}>
              <option value="">None</option>
              {bookings.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.reference}: {b.origin} to {b.destination}
                </option>
              ))}
            </select>
          </Field>
          <Field label="About a shipment (optional)">
            <select value={form.shipment} onChange={set("shipment")}>
              <option value="">None</option>
              {shipments.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.shipment_id}: {s.origin} to {s.destination}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <Field label="Subject (optional)">
          <input
            value={form.subject}
            onChange={set("subject")}
            maxLength={150}
            placeholder="A few words"
          />
        </Field>
        <Field label="Your message">
          <textarea
            rows="4"
            value={form.message}
            onChange={set("message")}
            maxLength={2000}
            required
            autoFocus
          />
        </Field>
        <div className="wizard-nav">
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button
            className="btn btn-primary"
            disabled={busy || !form.message.trim()}
          >
            {busy ? "Sending..." : "Send"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function Announce({ onClose, onDone }) {
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onDone((await api.post("announcements/", { title, body })).data);
    } catch (err) {
      setError(apiError(err));
      setBusy(false);
    }
  };
  return (
    <Modal title="Announcement to all customers" onClose={onClose}>
      <form onSubmit={submit}>
        {error && (
          <div className="error-box" role="alert">
            {error}
          </div>
        )}
        <p className="muted">
          Every customer gets this in their notifications. It is not a
          conversation, and they cannot reply to it.
        </p>
        <Field label="Title">
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            maxLength={120}
            required
          />
        </Field>
        <Field label="Message">
          <textarea
            rows="4"
            value={body}
            onChange={(e) => setBody(e.target.value)}
            maxLength={1000}
            required
          />
        </Field>
        <div className="wizard-nav">
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary" disabled={busy}>
            {busy ? "Sending..." : "Send to all customers"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function ChatPanel({ id, admin, base, onChanged }) {
  const myRole = admin ? "admin" : "customer";
  const [conv, setConv] = useState(null);
  const [msgs, setMsgs] = useState([]);
  const [error, setError] = useState("");
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState("");
  const lastId = useRef(0);
  const box = useRef(null);
  const stick = useRef(true);

  const markRead = useCallback(
    () =>
      api
        .post(`conversations/${id}/read/`)
        .then(onChanged)
        .catch(() => {}),
    [id, onChanged],
  );

  useEffect(() => {
    let alive = true;
    setConv(null);
    setMsgs([]);
    setError("");
    setText("");
    setSendError("");
    lastId.current = 0;
    stick.current = true;
    api
      .get(`conversations/${id}/`)
      .then((r) => {
        if (!alive) return;
        setConv(r.data);
        setMsgs(r.data.messages);
        lastId.current = r.data.messages.length
          ? r.data.messages[r.data.messages.length - 1].id
          : 0;
        markRead();
      })
      .catch(
        (e) =>
          alive &&
          setError(
            e.response?.status === 404
              ? "This conversation was not found."
              : apiError(e),
          ),
      );
    return () => {
      alive = false;
    };
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  usePolling(
    async () => {
      if (!conv) return;
      try {
        const r = await api.get(`conversations/${id}/messages/`, {
          params: { after: lastId.current },
        });
        const fresh = r.data.filter((m) => m.id > lastId.current);
        if (!fresh.length) return;
        lastId.current = fresh[fresh.length - 1].id;
        setMsgs((m) => [...m, ...fresh]);
        if (fresh.some((m) => m.sender_role !== myRole)) markRead();
      } catch {
        /* a missed poll is fine, the next one catches up */
      }
    },
    5000,
    [id, !!conv],
  );

  useEffect(() => {
    const el = box.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [msgs]);

  const onScroll = () => {
    const el = box.current;
    stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 120;
  };

  const send = async (e) => {
    e?.preventDefault();
    if (!text.trim() || sending) return;
    setSending(true);
    setSendError("");
    try {
      const { data } = await api.post(`conversations/${id}/messages/`, {
        body: text,
      });
      stick.current = true;
      lastId.current = Math.max(lastId.current, data.id);
      setMsgs((m) => (m.some((x) => x.id === data.id) ? m : [...m, data]));
      setText("");
      if (!admin && conv.status === "resolved")
        setConv((c) => ({ ...c, status: "open" }));
      onChanged();
    } catch (err) {
      setSendError(apiError(err));
    }
    setSending(false);
  };

  const setStatus = async (action) => {
    try {
      setConv((await api.post(`conversations/${id}/${action}/`)).data);
      onChanged();
    } catch (err) {
      setSendError(apiError(err));
    }
  };

  if (error)
    return (
      <div className="chat-panel">
        <div className="error-box" role="alert">
          {error}
        </div>
      </div>
    );
  if (!conv)
    return <div className="chat-panel muted pad">Loading conversation...</div>;

  let lastDay = "";
  return (
    <div className="chat-panel">
      <header className="chat-head">
        <Link
          to={base}
          className="chat-back"
          aria-label="Back to all conversations"
        >
          ← All conversations
        </Link>
        <div className="row-between">
          <div>
            <h3>{conv.subject}</h3>
            <div className="muted">
              {admin && (
                <>
                  From <b>{conv.customer_name}</b> ·{" "}
                </>
              )}
              {conv.topic_label}
              {conv.booking && (
                <>
                  {" "}
                  ·{" "}
                  <Link
                    to={
                      admin
                        ? `/admin/bookings?open=${conv.booking}`
                        : `/bookings/${conv.booking}`
                    }
                  >
                    {conv.booking_reference}
                  </Link>
                </>
              )}
              {conv.shipment && (
                <>
                  {" "}
                  ·{" "}
                  <Link to={`/shipments/${conv.shipment}`}>
                    {conv.shipment_reference}
                  </Link>
                </>
              )}
            </div>
          </div>
          <div className="row-actions">
            <span
              className={`sbadge ${conv.status === "open" ? "warn" : "ok"}`}
            >
              {conv.status === "open" ? "◔ Open" : "✔ Resolved"}
            </span>
            {admin &&
              (conv.status === "open" ? (
                <button
                  className="btn btn-secondary btn-sm"
                  onClick={() => setStatus("resolve")}
                >
                  Mark resolved
                </button>
              ) : (
                <button
                  className="btn btn-secondary btn-sm"
                  onClick={() => setStatus("reopen")}
                >
                  Reopen
                </button>
              ))}
          </div>
        </div>
      </header>

      <div
        className="chat-messages"
        ref={box}
        onScroll={onScroll}
        role="log"
        aria-live="polite"
        aria-label="Messages"
      >
        {msgs.map((m) => {
          const day = dayLabel(m.created_at);
          const sep = day !== lastDay;
          lastDay = day;
          return (
            <div key={m.id}>
              {sep && (
                <div className="day-sep">
                  <span>{day}</span>
                </div>
              )}
              <div className={`bubble-row ${m.is_mine ? "mine" : "theirs"}`}>
                <div className="bubble">
                  <div className="bubble-meta">
                    <b>{m.is_mine ? "You" : m.sender_name}</b> ·{" "}
                    {new Date(m.created_at).toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </div>
                  <div className="bubble-text">{m.body}</div>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {conv.status === "resolved" && (
        <div className="notice">
          {admin
            ? `Resolved${conv.resolved_at ? ` on ${dateOnly(conv.resolved_at)}` : ""}. A reply from the customer reopens it.`
            : "This conversation is marked resolved. Send a message if you need more help, and it will reopen."}
        </div>
      )}
      {sendError && (
        <div className="error-box" role="alert">
          {sendError}
        </div>
      )}
      <form className="chat-compose" onSubmit={send}>
        <textarea
          rows="2"
          value={text}
          maxLength={2000}
          placeholder={
            admin ? "Reply to the customer..." : "Write your message..."
          }
          aria-label="Message"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send();
            }
          }}
        />
        <button className="btn btn-primary" disabled={sending || !text.trim()}>
          {sending ? "Sending..." : "Send"}
        </button>
      </form>
      <small className="muted pad">
        Enter to send · Shift+Enter for a new line
        {text.length > 1800 ? ` · ${2000 - text.length} characters left` : ""}
      </small>
    </div>
  );
}

export default function Inbox() {
  const admin = isAdmin();
  const base = admin ? "/admin/inbox" : "/messages";
  const { id } = useParams();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const openId = id ? Number(id) : null;

  const [list, setList] = useState(null);
  const [listError, setListError] = useState("");
  const [summary, setSummary] = useState(null);
  const [status, setStatus] = useSessionState(
    admin ? "inbox-admin-status" : "inbox-status",
    admin ? "open" : "",
  );
  const [unreadOnly, setUnreadOnly] = useSessionState("inbox-unread", false);
  const [q, setQ] = useSessionState("inbox-search", "");
  const [qNow, setQNow] = useState("");
  const [modal, setModal] = useState(null);
  const [toast, setToast] = useState("");

  useEffect(() => {
    const t = setTimeout(() => setQNow(q), 300);
    return () => clearTimeout(t);
  }, [q]);

  // links like /messages?new=1&booking=5 open the new-message form already filled in
  useEffect(() => {
    if (!admin && params.get("new")) {
      setModal({
        new: {
          topic: params.get("topic"),
          booking: params.get("booking"),
          shipment: params.get("shipment"),
        },
      });
      setParams({}, { replace: true });
    }
  }, [admin, params, setParams]);

  const loadList = useCallback(async () => {
    try {
      const p = admin
        ? {
            status: status || undefined,
            unread: unreadOnly ? 1 : undefined,
            q: qNow || undefined,
          }
        : {};
      setList((await api.get("conversations/", { params: p })).data);
      setListError("");
      if (admin)
        api
          .get("conversations/summary/")
          .then((r) => setSummary(r.data))
          .catch(() => {});
    } catch (e) {
      setListError(apiError(e));
    }
  }, [admin, status, unreadOnly, qNow]);
  usePolling(loadList, 15000, [loadList]);

  const changed = useCallback(() => {
    loadList();
    window.dispatchEvent(new Event("messages-changed"));
  }, [loadList]);

  const shown = !list
    ? null
    : admin
      ? list
      : list.filter((c) => !status || c.status === status);

  return (
    <div className="page wide">
      <div className="row-between">
        <h2>{admin ? "Inbox" : "Messages"}</h2>
        <div className="row-actions">
          {admin && (
            <button
              className="btn btn-secondary"
              onClick={() => setModal({ announce: true })}
            >
              Send announcement
            </button>
          )}
          {!admin && (
            <button
              className="btn btn-primary"
              onClick={() => setModal({ new: {} })}
            >
              New message
            </button>
          )}
        </div>
      </div>
      {toast && (
        <div className="success-box" role="status">
          {toast}
        </div>
      )}

      <div className={`chat-layout ${openId ? "has-open" : ""}`}>
        <aside className="chat-list card" aria-label="Conversations">
          {admin && summary && (
            <div className="inbox-summary">
              <span>
                <b>{summary.open}</b> open
              </span>
              <span>
                <b>{summary.unread}</b> unread
              </span>
              <span>
                <b>{summary.resolved}</b> resolved
              </span>
            </div>
          )}
          <div className="tabs" role="tablist">
            {(admin
              ? [
                  ["open", "Open"],
                  ["resolved", "Resolved"],
                  ["", "All"],
                ]
              : [
                  ["", "All"],
                  ["open", "Open"],
                  ["resolved", "Resolved"],
                ]
            ).map(([key, label]) => (
              <button
                key={label}
                role="tab"
                aria-selected={status === key}
                className={status === key ? "on" : ""}
                onClick={() => setStatus(key)}
              >
                {label}
              </button>
            ))}
          </div>
          {admin && (
            <div className="chat-filters">
              <input
                className="search"
                placeholder="Search customer or subject"
                aria-label="Search conversations"
                value={q}
                onChange={(e) => setQ(e.target.value)}
              />
              <label>
                <input
                  type="checkbox"
                  checked={unreadOnly}
                  onChange={(e) => setUnreadOnly(e.target.checked)}
                />{" "}
                Unread only
              </label>
            </div>
          )}

          {listError && (
            <div className="error-box" role="alert">
              {listError}{" "}
              <button className="link-btn" onClick={loadList}>
                Try again
              </button>
            </div>
          )}
          {shown === null && !listError && (
            <p className="muted pad">Loading conversations...</p>
          )}
          {shown?.length === 0 && (
            <div className="empty">
              <p>
                {admin
                  ? "No conversations match."
                  : status
                    ? "No conversations in this list."
                    : "You have not sent any messages yet. Ask us about a booking, a cargo requirement or a shipment."}
              </p>
              {!admin && !status && (
                <button
                  className="btn btn-primary"
                  onClick={() => setModal({ new: {} })}
                >
                  Write a message
                </button>
              )}
            </div>
          )}
          {shown?.map((c) => (
            <Link
              key={c.id}
              to={`${base}/${c.id}`}
              className={`conv-row ${c.id === openId ? "on" : ""} ${c.unread_count ? "unread" : ""}`}
            >
              <div className="conv-top">
                <b>{admin ? c.customer_name : c.subject}</b>
                <small className="muted">{chatTime(c.last_message_at)}</small>
              </div>
              {admin && <div className="conv-subject">{c.subject}</div>}
              <div className="conv-preview">
                {c.last_sender_role === (admin ? "admin" : "customer")
                  ? "You: "
                  : ""}
                {c.last_body}
              </div>
              <div className="conv-tags">
                {c.status === "resolved" && (
                  <span className="sbadge ok">✔ Resolved</span>
                )}
                {c.unread_count > 0 && (
                  <span
                    className="unread-pill"
                    aria-label={`${c.unread_count} unread`}
                  >
                    {c.unread_count} new
                  </span>
                )}
              </div>
            </Link>
          ))}
        </aside>

        <section className="chat-main card">
          {openId ? (
            <ChatPanel
              key={openId}
              id={openId}
              admin={admin}
              base={base}
              onChanged={changed}
            />
          ) : (
            <div className="empty">
              <p>
                {admin
                  ? "Select a conversation to read and reply."
                  : "Select a conversation, or write a new message."}
              </p>
            </div>
          )}
        </section>
      </div>

      {modal?.new && (
        <NewConversation
          prefill={modal.new}
          onClose={() => setModal(null)}
          onCreated={(c) => {
            setModal(null);
            changed();
            navigate(`${base}/${c.id}`);
          }}
        />
      )}
      {modal?.announce && (
        <Announce
          onClose={() => setModal(null)}
          onDone={(d) => {
            setModal(null);
            setToast(`Announcement sent to ${d.sent_to} customer(s).`);
          }}
        />
      )}
    </div>
  );
}
