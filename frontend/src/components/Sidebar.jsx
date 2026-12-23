import { Link, NavLink } from 'react-router-dom'

import { useAuth } from '../context/auth'


function Sidebar() {
  const { user } = useAuth()

  const canManageOperations = (
    user?.role === 'admin'
    || user?.role === 'dispatcher'
  )

  const canViewGPS = (
    canManageOperations
    || user?.role === 'driver'
  )

  const canAccessOrderIntake = (
    user?.role === 'customer'
    || user?.role === 'dispatcher'
  )

  // F15 - SRS actors: Dispatcher, Driver, Customer.
  const canViewEta = (
    user?.role === 'dispatcher'
    || user?.role === 'driver'
    || user?.role === 'customer'
  )

  const navClass = ({ isActive }) =>
    `workspace-navlink ${isActive ? 'is-active' : ''}`

  return (
    <aside className="workspace-sidebar">
      <Link
        to="/dashboard"
        className="brand workspace-brand"
      >
        <span className="brand-symbol">
          F
        </span>

        FleetPulse
      </Link>

      <nav
        className="workspace-nav"
        aria-label="Dashboard navigation"
      >
        <span className="workspace-nav-label">
          WORKSPACE
        </span>

        <NavLink
          to="/dashboard"
          end
          className={navClass}
        >
          Dashboard
        </NavLink>

        {canAccessOrderIntake && (
          <NavLink
            to="/orders"
            className={navClass}
          >
            {user?.role === 'customer'
              ? 'My Orders'
              : 'Order Intake'}
          </NavLink>
        )}

        {user?.role === 'customer' && (
          <NavLink
            to="/my-orders"
            className={navClass}
          >
            Order Tracking
          </NavLink>
        )}

        {canAccessOrderIntake && (
          <NavLink
            to="/pricing"
            className={navClass}
          >
            Pricing Engine
          </NavLink>
        )}

       <NavLink
          to="/order-lifecycle"
          className={navClass}
        >
          {user?.role === 'customer'
            ? 'Order Progress'
            : user?.role === 'driver'
            ? 'Assigned Orders'
            : 'Order Lifecycle'}
        </NavLink>

        <NavLink
          to="/delivery-proof"
          className={navClass}
        >
          Delivery Proof
        </NavLink>

        <NavLink
          to="/notifications"
          className={navClass}
        >
          Notifications
        </NavLink>

        {canViewEta && (
          <NavLink
            to="/eta"
            className={navClass}
          >
            {user?.role === 'customer'
              ? 'Delivery ETA'
              : 'ETA Prediction'}
          </NavLink>
        )}

        {canManageOperations && (
          <>
            <NavLink
              to="/fleet"
              className={navClass}
            >
              Fleet Management
            </NavLink>

            <NavLink
              to="/drivers"
              className={navClass}
            >
              Driver Management
            </NavLink>

            <NavLink
              to="/shifts"
              className={navClass}
            >
              Shift Roster
            </NavLink>

            <NavLink
              to="/maintenance"
              className={navClass}
            >
              Maintenance Alerts
            </NavLink>

            <NavLink
              to="/dispatch"
              className={navClass}
            >
              Dispatch Planning
            </NavLink>

            {user?.role === 'dispatcher' && (
              <NavLink
                to="/capacity-check"
                className={navClass}
              >
                Capacity Check
              </NavLink>
            )}

            <NavLink
              to="/routes"
              className={navClass}
            >
              Route Distance &amp; Time
            </NavLink>

            <NavLink
              to="/stop-sequencing"
              className={navClass}
            >
              Stop Sequencing
            </NavLink>
          </>
        )}

        {canViewGPS && (
          <NavLink
            to="/gps-simulation"
            className={navClass}
          >
            Simulated GPS
          </NavLink>
        )}

        {canViewGPS && (
          <NavLink
            to="/map"
            className={navClass}
          >
            Map View
          </NavLink>
        )}
        
        {canViewGPS && (
          <NavLink
            to="/fuel-logs"
            className={navClass}
          >
            Fuel &amp; Mileage Log
          </NavLink>
        )}

        {canManageOperations && (
          <NavLink
            to="/reports"
            className={navClass}
          >
            Reports
          </NavLink>
        )}

        <Link
          to="/"
          className="workspace-navlink"
        >
          Homepage
        </Link>
      </nav>

      <div className="workspace-sidebar-footer">
        <span className="workspace-nav-label">
          ACCOUNT ROLE
        </span>

        <strong className="workspace-role">
          {user?.role || 'User'}
        </strong>
      </div>
    </aside>
  )
}

export default Sidebar
