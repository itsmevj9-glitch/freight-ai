import { useEffect, useRef } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { getRole, isLoggedIn } from "../auth";

// Pages that are a starting point: there is nothing sensible to go "back" to.
const ROOT = new Set(["/", "/login", "/register", "/dashboard"]);

// Where to go when there is no earlier page inside the app (a bookmark, a new tab, a pasted link).
const FALLBACKS = [
  [/^\/bookings\/\d+/, "/bookings"],
  [/^\/shipments\/\d+/, "/shipments"],
  [/^\/admin\/inbox\/\d+/, "/admin/inbox"],
  [/^\/messages\/\d+/, "/messages"],
  [/^\/book$/, "/bookings"],
  [
    /^\/payments\/\d+/,
    () => (getRole() === "admin" ? "/admin/payments" : "/payments"),
  ],
  [/^\/payments$/, "/dashboard"],
];
const fallbackFor = (path) => {
  for (const [re, to] of FALLBACKS)
    if (re.test(path)) return typeof to === "function" ? to() : to;
  return isLoggedIn() ? "/dashboard" : "/";
};

export default function BackButton() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const previous = useRef(null);

  // remember the page we just left; when pathname changes, the cleanup sees the old value
  useEffect(
    () => () => {
      previous.current = pathname;
    },
    [pathname],
  );

  if (ROOT.has(pathname)) return null;

  const goBack = () => {
    const hasHistory = (window.history.state?.idx ?? 0) > 0;
    // never "go back" into the login or register page, and never leave the app
    const cameFromAuth = ["/login", "/register"].includes(previous.current);
    if (hasHistory && !cameFromAuth) navigate(-1);
    else navigate(fallbackFor(pathname), { replace: true });
  };

  return (
    <div className="backbar">
      <button
        type="button"
        className="back-btn"
        onClick={goBack}
        aria-label="Go back to the previous page"
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.4"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M19 12H5" />
          <path d="M11 6l-6 6 6 6" />
        </svg>
        Back
      </button>
    </div>
  );
}
