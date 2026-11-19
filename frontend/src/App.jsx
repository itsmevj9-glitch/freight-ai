import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import RoleRoute from "./components/RoleRoute";
import AboutPage from "./pages/About";
import AdminBookings from "./pages/AdminBookings";
import AdminPayments from "./pages/AdminPayments";
import BookingDetail from "./pages/BookingDetail";
import BookingWizard from "./pages/booking/BookingWizard";
import Dashboard from "./pages/Dashboard";
import Home from "./pages/Home";
import Inbox from "./pages/Inbox";
import InvoiceDetail from "./pages/InvoiceDetail";
import Payments from "./pages/Payments";
import Login from "./pages/Login";
import MyBookings from "./pages/MyBookings";
import Notifications from "./pages/Notifications";
import Register from "./pages/Register";
import ShipmentDetail from "./pages/ShipmentDetail";
import ShipmentList from "./pages/ShipmentList";
import "./styles/pages.css";

export default function App() {
  return (
    <BrowserRouter>
      <Layout>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/about" element={<AboutPage />} />
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />

          <Route
            path="/dashboard"
            element={
              <RoleRoute>
                <Dashboard />
              </RoleRoute>
            }
          />
          <Route
            path="/notifications"
            element={
              <RoleRoute>
                <Notifications />
              </RoleRoute>
            }
          />
          <Route
            path="/shipments"
            element={
              <RoleRoute>
                <ShipmentList />
              </RoleRoute>
            }
          />
          <Route
            path="/shipments/:id"
            element={
              <RoleRoute>
                <ShipmentDetail />
              </RoleRoute>
            }
          />

          {/* customers only: administrators manage shipments, they do not book as customers */}
          {/* administrators only: review, approve or reject customer requests */}
          <Route
            path="/admin/bookings"
            element={
              <RoleRoute role="admin">
                <AdminBookings />
              </RoleRoute>
            }
          />
          <Route
            path="/admin/inbox"
            element={
              <RoleRoute role="admin">
                <Inbox />
              </RoleRoute>
            }
          />
          <Route
            path="/admin/inbox/:id"
            element={
              <RoleRoute role="admin">
                <Inbox />
              </RoleRoute>
            }
          />
          <Route
            path="/messages"
            element={
              <RoleRoute role="customer">
                <Inbox />
              </RoleRoute>
            }
          />
          <Route
            path="/messages/:id"
            element={
              <RoleRoute role="customer">
                <Inbox />
              </RoleRoute>
            }
          />
          <Route
            path="/admin/payments"
            element={
              <RoleRoute role="admin">
                <AdminPayments />
              </RoleRoute>
            }
          />
          <Route
            path="/payments"
            element={
              <RoleRoute role="customer">
                <Payments />
              </RoleRoute>
            }
          />
          <Route
            path="/payments/:id"
            element={
              <RoleRoute>
                <InvoiceDetail />
              </RoleRoute>
            }
          />
          <Route
            path="/book"
            element={
              <RoleRoute role="customer">
                <BookingWizard />
              </RoleRoute>
            }
          />
          <Route
            path="/bookings"
            element={
              <RoleRoute role="customer">
                <MyBookings />
              </RoleRoute>
            }
          />
          <Route
            path="/bookings/:id"
            element={
              <RoleRoute role="customer">
                <BookingDetail />
              </RoleRoute>
            }
          />

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  );
}
