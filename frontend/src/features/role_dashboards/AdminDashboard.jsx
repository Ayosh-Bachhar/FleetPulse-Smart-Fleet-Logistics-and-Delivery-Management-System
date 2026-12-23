import StatCard from '../../components/common/StatCard'

import {
  formatNumber,
  formatPercent,
} from '../../utils/formatters'

import {
  BreakdownPanel,
  DeliveriesPanel,
  FuelPanel,
  PerformancePanel,
} from './DashboardPanels'


function AdminDashboard({ data }) {
  return (
    <>
      <div className="stat-grid">
        <StatCard
          label="Total orders"
          value={formatNumber(data.total_orders)}
          hint={`${data.delivered_today} delivered today`}
          to="/order-lifecycle"
        />

        <StatCard
          label="On-time trips"
          value={formatPercent(
            data.performance.on_time_percent
          )}
          hint={`${data.performance.measured_trips} trip(s) measured`}
        />

        <StatCard
          label="Active trips"
          value={formatNumber(data.active_trips)}
          hint={`${data.delayed_active_trips} delayed`}
          warning={data.delayed_active_trips > 0}
          to="/map"
        />

        <StatCard
          label="Vehicles"
          value={formatNumber(data.total_vehicles)}
          to="/fleet"
        />

        <StatCard
          label="Vehicles needing service"
          value={formatNumber(data.vehicles_needing_service)}
          warning={data.vehicles_needing_service > 0}
          to="/maintenance"
        />

        <StatCard
          label="Active users"
          value={formatNumber(data.active_users)}
        />
      </div>

      <DeliveriesPanel days={data.deliveries_last_7_days} />

      <div className="dashboard-columns">
        <BreakdownPanel
          title="Orders by status"
          description="All orders in the system."
          items={data.orders_by_status}
        />

        <BreakdownPanel
          title="Vehicles by status"
          description="The whole fleet."
          items={data.vehicles_by_status}
        />

        <PerformancePanel
          performance={data.performance}
          description="All completed trips of the company."
        />

        <FuelPanel
          fuel={data.fuel}
          description="All recorded fuel logs."
        />

        <BreakdownPanel
          title="Users by role"
          description="Active accounts only."
          items={data.users_by_role}
        />
      </div>
    </>
  )
}


export default AdminDashboard