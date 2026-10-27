import { Navigate } from 'react-router-dom';
import { getRole, isLoggedIn } from '../auth';

// <RoleRoute>                 any logged-in user
// <RoleRoute role="admin">    admins only
// <RoleRoute role="customer"> customers only
export default function RoleRoute({ role, children }) {
  if (!isLoggedIn()) return <Navigate to="/login" replace />;
  if (role && getRole() !== role) return <Navigate to="/dashboard" replace />;
  return children;
}
