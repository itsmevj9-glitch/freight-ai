import { Link, useLocation } from "react-router-dom";

// Pages where the button should not appear
const HIDDEN_ON = ["/", "/login", "/register", "/dashboard"];

export default function FloatingDashboardButton() {
  const { pathname } = useLocation();
  const loggedIn = !!localStorage.getItem("access");

  if (!loggedIn || HIDDEN_ON.includes(pathname)) return null;

  return (
    <Link to="/dashboard" className="fab" title="Back to dashboard">
      <span className="fab-icon">📊</span>
      <span className="fab-text">Dashboard</span>
    </Link>
  );
}
