import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { getRole } from '../auth';
import BackButton from './BackButton';
import Navbar from './Navbar';

// Which background picture suits each page. The CSS (index.css) draws it and adds a readability wash.
function backgroundFor(path, role) {
  if (path === '/') return 'home';
  if (path === '/login' || path === '/register') return 'auth';
  if (path === '/book' || path.startsWith('/bookings')) return 'booking';
  if (path.startsWith('/shipments')) return 'tracking';
  if (path.startsWith('/messages') || path.startsWith('/admin/inbox') || path === '/notifications') return 'plain';
  if (path.startsWith('/admin') || (path === '/dashboard' && role === 'admin')) return 'admin';
  if (path === '/about') return 'about';
  return 'plain';
}

export default function Layout({ children }) {
  const { pathname } = useLocation();

  useEffect(() => {
    document.body.dataset.bg = backgroundFor(pathname, getRole());
    window.scrollTo(0, 0);
  }, [pathname]);

  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <Navbar />
      <BackButton />
      <main id="main" className="app-main" tabIndex={-1}>
        {children}
      </main>
      <footer className="site-footer">
        <div className="footer-container">
          {/* Brand Section */}
          <div className="footer-brand">
            <h2>
              <span className="footer-icon">🚆</span> FreightAI
            </h2>

            <p>
              Smarter freight logistics powered by AI. Making goods
              transportation more intelligent, transparent and efficient.
            </p>
          </div>

          {/* Quick Links */}
          <div className="footer-links">
            <h3>Quick Links</h3>
            <a href="/">Home</a>
            <a href="/about">About Us</a>
            <a href="/book">Book Freight</a>
            <a href="/shipments">Track Shipment</a>
          </div>

          {/* Features */}
          <div className="footer-links">
            <h3>Our Platform</h3>
            <p>AI Delay Prediction</p>
            <p>Smart Route Comparison</p>
            <p>Shipment Tracking</p>
            <p>Freight Intelligence</p>
          </div>

          {/* Disclaimer */}
          <div className="footer-disclaimer">
            <h3>Project Information</h3>
            <p>
              FreightAI is an academic prototype developed to demonstrate
              AI-assisted freight logistics.
            </p>
            <p className="footer-note">
              Routes, prices, capacity and delays are simulated sample data and
              do not represent live railway information.
            </p>
          </div>
        </div>

        <div className="footer-bottom">
          <p>© {new Date().getFullYear()} FreightAI. All rights reserved.</p>
          <p>
            Built with React · Django REST Framework · MySQL · Machine Learning
          </p>
        </div>
      </footer>
    </>
  );
}
