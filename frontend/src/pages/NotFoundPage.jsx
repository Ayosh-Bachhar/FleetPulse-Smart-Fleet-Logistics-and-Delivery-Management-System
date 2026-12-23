import { Link } from 'react-router-dom'

import { useAuth } from '../context/auth'


function NotFoundPage() {
  const { user } = useAuth()

  return (
    <>
      <header className="site-header">
        <Link to="/" className="brand">
          <span className="brand-symbol">F</span>
          FleetPulse
        </Link>
      </header>

      <main className="auth-container">
        <section className="auth-card">
          <h1 className="page-title">Page not found</h1>

          <p className="page-subtitle">
            This page does not exist. Check the address,
            or go back and try again.
          </p>

          <Link
            to={user ? '/dashboard' : '/'}
            className="button button-primary button-block"
          >
            {user ? 'Go to dashboard' : 'Go to homepage'}
          </Link>
        </section>
      </main>
    </>
  )
}


export default NotFoundPage