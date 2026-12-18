import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import PublicTrackingInfo from './PublicTrackingInfo'
import { getPublicTracking } from './publicTrackingApi'


// F15 recalculates the ETA every five seconds.
const REFRESH_MS = 10000


function PublicTrackingPage() {
  const { trackingId } = useParams()

  const [tracking, setTracking] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notFound, setNotFound] = useState(false)
  const [updatedAt, setUpdatedAt] = useState(null)


  useEffect(() => {
    let active = true
    let interval = null

    const controller = new AbortController()

    async function refresh() {
      try {
        const result = await getPublicTracking(
          trackingId,
          controller.signal
        )

        if (active) {
          setTracking(result)
          setError('')
          setNotFound(false)
          setUpdatedAt(new Date())
        }

      } catch (err) {
        if (!active || controller.signal.aborted) return

        if (err.response?.status === 404) {
          setNotFound(true)
          setTracking(null)
          window.clearInterval(interval)
        } else {
          setError(
            'Unable to load tracking details. '
            + 'Retrying automatically.'
          )
        }

      } finally {
        if (active) {
          setLoading(false)
        }
      }
    }

    refresh()

    interval = window.setInterval(refresh, REFRESH_MS)

    return () => {
      active = false
      controller.abort()
      window.clearInterval(interval)
    }
  }, [trackingId])


  return (
    <>
      <header className="site-header">
        <Link to="/" className="brand">
          <span className="brand-symbol">F</span>
          FleetPulse
        </Link>
      </header>

      <main className="tracking-container">
        <section className="auth-card tracking-card">
          <p className="workspace-eyebrow">
            PUBLIC TRACKING
          </p>

          <h1 className="page-title">
            Track your delivery
          </h1>

          {loading && !tracking && !notFound && (
            <p className="page-subtitle">
              Loading tracking details...
            </p>
          )}

          {notFound && (
            <p className="notice notice-error" role="alert">
              This tracking link is not valid. Check that
              you copied the whole link.
            </p>
          )}

          {error && (
            <p className="notice notice-error" role="alert">
              {error}
            </p>
          )}

          {tracking && (
            <>
              <PublicTrackingInfo tracking={tracking} />

              <p className="tracking-refresh-note">
                Updates automatically every 10 seconds.
                {updatedAt
                  && ` Last refreshed ${updatedAt.toLocaleTimeString()}.`}
              </p>
            </>
          )}
        </section>
      </main>
    </>
  )
}


export default PublicTrackingPage