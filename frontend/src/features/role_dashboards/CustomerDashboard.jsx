import StatCard from '../../components/common/StatCard'
import OrderStatusBadge from '../order_lifecycle/OrderStatusBadge'
import { etaSummary } from '../public_tracking/trackingFormat'

import {
  formatDateTime,
  formatNumber,
} from '../../utils/formatters'

import {
  BreakdownPanel,
  DashboardPanel,
} from './DashboardPanels'


function CustomerDashboard({ data }) {
  const delivered = data.total_orders - data.orders_in_progress

  return (
    <>
      <div className="stat-grid">
        <StatCard
          label="My orders"
          value={formatNumber(data.total_orders)}
          to="/orders"
        />

        <StatCard
          label="In progress"
          value={formatNumber(data.orders_in_progress)}
          hint={`${data.delayed_orders} delayed`}
          warning={data.delayed_orders > 0}
          to="/my-orders"
        />

        <StatCard
          label="Delivered"
          value={formatNumber(delivered)}
          to="/delivery-proof"
        />

        <StatCard
          label="Total delivery charges"
          value={`${formatNumber(data.total_charges, 2)} ${data.currency}`}
          hint={
            data.unpriced_orders > 0
              ? `${data.unpriced_orders} order(s) not priced yet`
              : 'All orders priced'
          }
          to="/pricing"
        />
      </div>

      <DashboardPanel
        title="Recent orders"
        description="Your five newest orders."
      >
        {data.recent_orders.length === 0 ? (
          <p className="workspace-description">
            You have no orders yet. Place one in My Orders.
          </p>
        ) : (
          <div className="fleet-table-container">
            <table className="fleet-table dashboard-table">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Delivery address</th>
                  <th>Placed on</th>
                  <th>Status</th>
                  <th>Estimated arrival</th>
                </tr>
              </thead>

              <tbody>
                {data.recent_orders.map((order) => (
                  <tr
                    key={order.order_id}
                    className={
                      order.is_delayed ? 'eta-row-delayed' : ''
                    }
                  >
                    <td>
                      <strong>{order.reference_code}</strong>
                    </td>

                    <td>{order.delivery_address}</td>

                    <td>{formatDateTime(order.created_at)}</td>

                    <td>
                      <OrderStatusBadge
                        status={order.order_status}
                      />
                    </td>

                    <td>
                      {etaSummary(order)}

                      {order.is_delayed && (
                        <>
                          {' '}
                          <span className="eta-badge eta-badge-delayed">
                            Delayed
                          </span>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DashboardPanel>

      <BreakdownPanel
        title="My orders by status"
        items={data.orders_by_status}
      />
    </>
  )
}


export default CustomerDashboard