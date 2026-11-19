import { useEffect, useState } from 'react';

// Like useState, but remembered for this browser tab. Filters and searches survive a trip to
// another page and back (the back button), and are forgotten when the tab is closed.
export default function useSessionState(key, initial) {
  const [value, setValue] = useState(() => {
    try {
      const raw = sessionStorage.getItem(`ui:${key}`);
      return raw === null ? initial : JSON.parse(raw);
    } catch { return initial; }
  });
  useEffect(() => {
    try { sessionStorage.setItem(`ui:${key}`, JSON.stringify(value)); } catch { /* private mode: just do not remember */ }
  }, [key, value]);
  return [value, setValue];
}
