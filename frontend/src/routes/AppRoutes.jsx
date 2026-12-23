import { lazy, Suspense } from 'react'
import {
  BrowserRouter,
  Routes,
  Route,
  Navigate,
} from 'react-router-dom'

import { useAuth } from '../context/auth'

import App from '../App'
import MainLayout from '../layouts/MainLayout'
import ProtectedRoute from './ProtectedRoute'

import RegisterPage from '../features/accounts/RegisterPage'
import LoginPage from '../features/accounts/LoginPage'
import ForgotPasswordPage from '../features/accounts/ForgotPasswordPage'
import ResetPasswordPage from '../features/accounts/ResetPasswordPage'

import FleetManagementPage from '../features/fleet_management/FleetManagementPage'
import DriverManagementPage from '../features/driver_management/DriverManagementPage'
import ShiftRosterPage from '../features/shift_roster/ShiftRosterPage'
import MaintenanceAlertsPage from '../features/maintenance_alerts/MaintenanceAlertsPage'
import DispatchPlanningPage from '../features/dispatch_planning/DispatchPlanningPage'
import RouteDistanceAndTimePage from '../features/route_distance_and_time/RouteDistanceAndTimePage'
import StopSequencingPage from '../features/stop_sequencing/StopSequencingPage'
import SimulationControlPage from '../features/simulated_gps/SimulationControlPage'
import OrderIntakePage from '../features/order_intake/OrderIntakePage'
import OrderLifecyclePage from '../features/order_lifecycle/OrderLifecyclePage'
import FuelAndMileageLogPage from '../features/fuel_and_mileage_log/FuelAndMileageLogPage'
import CapacityCheckPage from '../features/capacity_check/CapacityCheckPage'
import PricingEnginePage from '../features/pricing_engine/PricingEnginePage'
import DeliveryProofPage from '../features/delivery_proof/DeliveryProofPage'
import EtaPredictionPage from '../features/eta_prediction/EtaPredictionPage'
import NotificationsPage from '../features/notifications/NotificationsPage'
import NotFoundPage from '../pages/NotFoundPage'


// F16 - Leaflet is large, so the map page is loaded
// only when it is opened (keeps the main bundle small).
const MapViewPage = lazy(
  () => import('../features/map_view/MapViewPage')
)

// F17 - Loaded the same way, so the bundle stays
// below the 500 kB build warning.
const PublicTrackingPage = lazy(
  () => import('../features/public_tracking/PublicTrackingPage')
)
const MyOrdersPage = lazy(
  () => import('../features/public_tracking/MyOrdersPage')
)

// F19 - One dashboard page for all four roles.
const RoleDashboardPage = lazy(
  () => import('../features/role_dashboards/RoleDashboardPage')
)

// F20 - Loaded only when a report is opened.
const ReportsAndExportPage = lazy(
  () => import('../features/reports_and_export/ReportsAndExportPage')
)

function PageLoading() {
  return (
    <p className="workspace-description">
      Loading page...
    </p>
  )
}

function LoginRoute() {
  const { user, authLoading } = useAuth()

  if (!authLoading && user) {
    return <Navigate to="/dashboard" replace />
  }

  return <LoginPage />
}


function AppRoutes() {
  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/"
          element={<App />}
        />

        <Route
          path="/register"
          element={<RegisterPage />}
        />

        <Route
          path="/login"
          element={<LoginRoute />}
        />

        <Route
          path="/forgot-password"
          element={<ForgotPasswordPage />}
        />

        <Route
          path="/reset-password"
          element={<ResetPasswordPage />}
        />

        {/* F17 - Public tracking: no login needed */}
        <Route
          path="/track/:trackingId"
          element={
            <Suspense fallback={<PageLoading />}>
              <PublicTrackingPage />
            </Suspense>
          }
        />

        <Route element={<ProtectedRoute />}>
          <Route element={<MainLayout />}>

            <Route
              path="/maintenance"
              element={<MaintenanceAlertsPage />}
            />

            <Route
              path="/dashboard"
              element={
                <Suspense fallback={<PageLoading />}>
                  <RoleDashboardPage />
                </Suspense>
              }
            />

            <Route
              path="/fleet"
              element={<FleetManagementPage />}
            />

            <Route
              path="/drivers"
              element={<DriverManagementPage />}
            />

            <Route
              path="/shifts"
              element={<ShiftRosterPage />}
            />

            <Route
              path="/dispatch"
              element={<DispatchPlanningPage />}
            />

            <Route
              path="/routes"
              element={<RouteDistanceAndTimePage />}
            />

            <Route
              path="/stop-sequencing"
              element={<StopSequencingPage />}
            />

            <Route
              path="/gps-simulation"
              element={<SimulationControlPage />}
            />

            <Route
              path="/orders"
              element={<OrderIntakePage />}
            />

            <Route
              path="/order-lifecycle"
              element={<OrderLifecyclePage />}
            />
            
            <Route
              path="/fuel-logs"
              element={<FuelAndMileageLogPage />}
            />

            <Route
              path="/capacity-check"
              element={<CapacityCheckPage />}
            />

            <Route
              path="/pricing"
              element={<PricingEnginePage />}
            />

            <Route
              path="/delivery-proof"
              element={<DeliveryProofPage />}
            />

            <Route
              path="/eta"
              element={<EtaPredictionPage />}
            />

            <Route
              path="/map"
              element={
                <Suspense
                  fallback={
                    <p className="workspace-description">
                      Loading map...
                    </p>
                  }
                >
                  <MapViewPage />
                </Suspense>
              }
            />

            <Route
              path="/my-orders"
              element={
                <Suspense fallback={<PageLoading />}>
                  <MyOrdersPage />
                </Suspense>
              }
            />

            <Route
              path="/notifications"
              element={<NotificationsPage />}
            />

            <Route
              path="/reports"
              element={
                <Suspense fallback={<PageLoading />}>
                  <ReportsAndExportPage />
                </Suspense>
              }
            />

          </Route>
        </Route>

        {/* Any address that matches no route above */}
        <Route
          path="*"
          element={<NotFoundPage />}
        />
      </Routes>
    </BrowserRouter>
  )
}

export default AppRoutes