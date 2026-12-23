import { useEffect, useState } from 'react'

import { useAuth } from '../../context/auth'

import AdminDashboard from './AdminDashboard'
import CustomerDashboard from './CustomerDashboard'
import DispatcherDashboard from './DispatcherDashboard'
import DriverDashboard from './DriverDashboard'
import { getRoleDashboard } from './roleDashboardsApi'


const REFRESH_MS = 15000

const DASHBOARDS = {
  admin: {
    component: AdminDashboard,
    eyebrow: 'ADMIN DASHBOARD',
    description:
      'Company-wide deliveries, fleet, users and fuel costs.',
  },
  dispatcher: {
    component: DispatcherDashboard,
    eyebrow: 'DISPATCHER DASHBOARD',
    description:
      'Orders waiting for you, trips on the road and vehicles you can use.',
  },
  driver: {
    component: DriverDashboard,
    eyebrow: 'DRIVER DASHBOARD',
    description:
      'Your own trips, deliveries and fuel logs.',
  },
  customer: {
    component: CustomerDashboard,
    eyebrow: 'CUSTOMER DASHBOARD',
    description:
      'Your own orders, their progress and your delivery charges.',
  },
}


function errorMessage(error, fallback) {
  const detail = error.response?.data?.detail

  return typeof detail === 'string'
    ? detail
    : fallback
}


function RoleDashboardPage() {
  const { user } = useAuth()

  const [data, setData] = useState(null)
  const [error, setError] = useState('')


  useEffect(() => {
    let active = true

    const controller = new AbortController()

    async function refresh() {
      try {
        const result = await getRoleDashboard(
          controller.signal
        )

        if (active) {
          setData(result)
          setError('')
        }

      } catch (err) {
        if (active && !controller.signal.aborted) {
          setError(
            errorMessage(
              err,
              'Unable to load your dashboard.'
            )
          )
        }
      }
    }

    refresh()

    const interval = window.setInterval(
      refresh,
      REFRESH_MS
    )

    return () => {
      active = false
      controller.abort()
      window.clearInterval(interval)
    }
  }, [])


  const dashboard = DASHBOARDS[data?.role || user?.role]
  const Dashboard = dashboard?.component

  return (
    <section className="dashboard-page">
      <header>
        <p className="workspace-eyebrow">
          {dashboard?.eyebrow || 'DASHBOARD'}
        </p>

        <h1 className="workspace-heading">
          Welcome, {user?.full_name}.
        </h1>

        <p className="workspace-description">
          {dashboard?.description}
          {data
            && ` Last refreshed ${new Date(data.generated_at).toLocaleTimeString()}.`}
        </p>
      </header>

      {error && (
        <p className="notice notice-error" role="alert">
          {error}
        </p>
      )}

      {!data && !error && (
        <p className="workspace-description" role="status">
          Loading your dashboard...
        </p>
      )}

      {data && Dashboard && <Dashboard data={data} />}
    </section>
  )
}


export default RoleDashboardPage