import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import FloatingDashboardButton from "./components/FloatingDashboardButton";
import Navbar from "./components/Navbar";
import RoleRoute from "./components/RoleRoute";
import BookingDetail from "./pages/BookingDetail";
import BookingWizard from "./pages/booking/BookingWizard";
import Dashboard from "./pages/Dashboard";
import Home from "./pages/Home";
import Login from "./pages/Login";
import MyBookings from "./pages/MyBookings";
import Notifications from "./pages/Notifications";
import Register from "./pages/Register";
import ShipmentDetail from "./pages/ShipmentDetail";
import ShipmentList from "./pages/ShipmentList";
import "./styles/booking.css";

export default function App() {
  return (
    <BrowserRouter>
      <Navbar />
      <FloatingDashboardButton />
      <Routes>
        <Route path="/" element={<Home />} />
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
    </BrowserRouter>
  );
}
