import StatCard from '../../components/common/StatCard'
import OrderStatusBadge from '../order_lifecycle/OrderStatusBadge'

import {
  formatDateTime,
  formatNumber,
} from '../../utils/formatters'

import {
  BreakdownPanel,
  DashboardPanel,
  TripsPanel,
} from './DashboardPanels'


function DispatcherDashboard({ data }) {
  return (
    <>
      <div className="stat-grid">
        <StatCard
          label="Orders to prepare"
          value={formatNumber(data.orders_to_prepare)}
          hint="Placed, not in the warehouse yet"
          to="/order-lifecycle"
        />

        <StatCard
          label="Ready to dispatch"
          value={formatNumber(data.orders_ready_to_dispatch)}
          hint="In the warehouse without a trip"
          to="/dispatch"
        />

        <StatCard
          label="Rush orders waiting"
          value={formatNumber(data.rush_orders_waiting)}
          hint="Not on a trip yet"
          warning={data.rush_orders_waiting > 0}
          to="/dispatch"
        />

        <StatCard
          label="Active trips"
          value={formatNumber(data.active_trips)}
          hint={`${data.delayed_active_trips} delayed`}
          warning={data.delayed_active_trips > 0}
          to="/eta"
        />

        <StatCard
          label="Delivered today"
          value={formatNumber(data.delivered_today)}
          to="/delivery-proof"
        />

        <StatCard
          label="Vehicles available"
          value={`${data.dispatchable_vehicles} of ${data.total_vehicles}`}
          hint="Available and not due for service"
          to="/fleet"
        />

        <StatCard
          label="Vehicles needing service"
          value={formatNumber(data.vehicles_needing_service)}
          warning={data.vehicles_needing_service > 0}
          to="/maintenance"
        />

        <StatCard
          label="Trips without a fuel log"
          value={formatNumber(data.trips_without_fuel_log)}
          hint={`${data.unusual_fuel_logs} unusual fuel log(s)`}
          to="/fuel-logs"
        />
      </div>

      <TripsPanel
        trips={data.trips}
        total={data.active_trips}
        showDriver
      />

      <DashboardPanel
        title="Orders waiting for a trip"
        description="Up to five orders. Rush orders first, then the oldest."
      >
        {data.waiting_orders.length === 0 ? (
          <p className="workspace-description">
            No orders are waiting.
          </p>
        ) : (
          <div className="fleet-table-container">
            <table className="fleet-table dashboard-table">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Delivery address</th>
                  <th>Weight</th>
                  <th>Status</th>
                  <th>Placed on</th>
                </tr>
              </thead>

              <tbody>
                {data.waiting_orders.map((order) => (
                  <tr key={order.order_id}>
                    <td>
                      <strong>{order.reference_code}</strong>
                      {order.is_rush && ' (Rush)'}
                    </td>

                    <td>{order.delivery_address}</td>

                    <td>{formatNumber(order.weight_kg, 1)} kg</td>

                    <td>
                      <OrderStatusBadge
                        status={order.order_status}
                      />
                    </td>

                    <td>{formatDateTime(order.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DashboardPanel>

      <BreakdownPanel
        title="Orders by status"
        description={`All ${data.total_orders} orders.`}
        items={data.orders_by_status}
      />
    </>
  )
}


export default DispatcherDashboard