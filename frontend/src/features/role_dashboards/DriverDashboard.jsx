import StatCard from '../../components/common/StatCard'

import { formatNumber } from '../../utils/formatters'

import {
  FuelPanel,
  PerformancePanel,
  TripsPanel,
} from './DashboardPanels'


function DriverDashboard({ data }) {
  if (!data.profile_linked) {
    return (
      <p className="notice notice-error" role="status">
        Your login is not linked to a driver profile yet,
        so there are no trips to show. Ask an Admin or
        Dispatcher to add your email to your profile in
        Driver Management.
      </p>
    )
  }

  return (
    <>
      <div className="stat-grid">
        <StatCard
          label="Orders to deliver"
          value={formatNumber(data.orders_to_deliver)}
          hint="On your active trips"
          to="/order-lifecycle"
        />

        <StatCard
          label="Active trips"
          value={formatNumber(data.active_trips)}
          to="/map"
        />

        <StatCard
          label="Delivered today"
          value={formatNumber(data.delivered_today)}
          hint={`${data.delivered_total} in total`}
          to="/delivery-proof"
        />

        <StatCard
          label="Trips without a fuel log"
          value={formatNumber(data.trips_without_fuel_log)}
          warning={data.trips_without_fuel_log > 0}
          to="/fuel-logs"
        />
      </div>

      <TripsPanel
        trips={data.trips}
        total={data.active_trips}
      />

      <div className="dashboard-columns">
        <PerformancePanel
          performance={data.performance}
          description="Your completed trips."
        />

        <FuelPanel
          fuel={data.fuel}
          description="Fuel logs of your trips."
        />
      </div>
    </>
  )
}


export default DriverDashboard