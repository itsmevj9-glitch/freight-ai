export const money = (v) => `₹${Number(v || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;
export const dt = (v) => (v ? new Date(v).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '-');
export const dateOnly = (v) => (v ? new Date(v).toLocaleDateString([], { dateStyle: 'medium' }) : '-');
export const hoursText = (h) => {
  const n = Math.round(h);
  return n >= 24 ? `${Math.floor(n / 24)}d ${n % 24}h` : `${n}h`;
};
export const tonnesText = (kg) => {
  const k = Number(kg);
  return k >= 1000 ? `${(k / 1000).toLocaleString('en-IN', { maximumFractionDigits: 2 })} tonnes` : `${k} kg`;
};

// Turn a DRF error response into one readable sentence
export function apiError(err, fallback = 'Something went wrong. Please try again.') {
  if (!err?.response) return err?.message === 'Network Error'
    ? 'Cannot reach the server. Check that the backend is running.' : fallback;
  const d = err.response.data;
  if (!d || typeof d === 'string') return fallback;
  if (d.detail) return d.detail;
  return Object.entries(d)
    .map(([k, v]) => `${k.replace(/_/g, ' ')}: ${[].concat(v).join(' ')}`)
    .join('  ');
}

// Today (+offset days) as YYYY-MM-DD in the user's own time zone
export const isoDay = (offset = 0) => {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};

// Short time for chat lists: the time today, otherwise the date
export const chatTime = (v) => {
  if (!v) return '';
  const d = new Date(v);
  const now = new Date();
  return d.toDateString() === now.toDateString()
    ? d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    : d.toLocaleDateString([], { day: 'numeric', month: 'short' });
};
export const dayLabel = (v) => {
  const d = new Date(v);
  const now = new Date();
  const y = new Date(); y.setDate(now.getDate() - 1);
  if (d.toDateString() === now.toDateString()) return 'Today';
  if (d.toDateString() === y.toDateString()) return 'Yesterday';
  return d.toLocaleDateString([], { dateStyle: 'medium' });
};

// Money with paise, for invoices and receipts where every rupee and paisa matters
export const rupees = (v) => `₹${Number(v || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
