import {
    formatDateTime,
    formatDay,
    formatNumber,
    formatPercent,
  } from '../../utils/formatters'
  
  // Panels shared by the four role dashboards.

  const LABELS = {
    placed: 'Placed',
    warehouse: 'Warehouse',
    out_for_delivery: 'Out for Delivery',
    delivered: 'Delivered',

    available: 'Available',
    in_use: 'In use',
    maintenance: 'Maintenance',
    inactive: 'Inactive',

    admin: 'Admins',
    dispatcher: 'Dispatchers',
    driver: 'Drivers',
    customer: 'Customers',
  }


  export function DashboardPanel({
    title,
    description,
    children,
  }) {
    return (
      <section className="fleet-panel">
        <div className="fleet-panel-header">
          <div>
            <h2>{title}</h2>
            {description && <p>{description}</p>}
          </div>
        </div>

        {children}
      </section>
    )
  }


  // Horizontal bars, e.g. orders by status.
  export function BreakdownPanel({
    title,
    description,
    items,
  }) {
    const total = items.reduce(
      (sum, item) => sum + item.count,
      0
    )

    return (
      <DashboardPanel
        title={title}
        description={description}
      >
        <ul className="breakdown-list">
          {items.map((item) => {
            const percent = total > 0
              ? (item.count / total) * 100
              : 0
  
            return (
              <li
                key={item.key}
                title={`${LABELS[item.key] || item.key}: ${item.count} of ${total} (${Math.round(percent)}%)`}
              >
                <span>{LABELS[item.key] || item.key}</span>
  
                <span
                  className="breakdown-track"
                  aria-hidden="true"
                >
                  <span
                    className="breakdown-bar"
                    style={{ width: `${percent}%` }}
                  />
                </span>
  
                <strong>{formatNumber(item.count)}</strong>
              </li>
            )
          })}
        </ul>
      </DashboardPanel>
    )
  }
  
  
  // Delivered orders per day, last seven days.
  export function DeliveriesPanel({ days }) {
    const highest = Math.max(
      1,
      ...days.map((item) => item.delivered)
    )
  
    return (
      <DashboardPanel
        title="Deliveries in the last 7 days"
        description="Orders delivered with an accepted proof photo, by day."
      >
        <ol className="deliveries-chart">
          {days.map((item) => (
            <li
              key={item.day}
              title={`${formatDay(item.day)}: ${item.delivered} delivered`}
            >
              <strong>{item.delivered}</strong>
  
              <span
                className="deliveries-bar"
                style={{
                  height: `${(item.delivered / highest) * 120}px`,
                }}
                aria-hidden="true"
              />
  
              <span className="deliveries-day">
                {formatDay(item.day)}
              </span>
            </li>
          ))}
        </ol>
      </DashboardPanel>
    )
  }
  
  
  export function PerformancePanel({
    performance,
    description,
  }) {
    return (
      <DashboardPanel
        title="Delivery performance"
        description={description}
      >
        <dl className="dashboard-facts">
          <div>
            <dt>On time</dt>
            <dd>{formatPercent(performance.on_time_percent)}</dd>
          </div>
  
          <div>
            <dt>Completed trips</dt>
            <dd>{formatNumber(performance.completed_trips)}</dd>
          </div>
  
          <div>
            <dt>On-time trips</dt>
            <dd>{formatNumber(performance.on_time_trips)}</dd>
          </div>
  
          <div>
            <dt>Delayed trips</dt>
            <dd>{formatNumber(performance.delayed_trips)}</dd>
          </div>
        </dl>
  
        {performance.measured_trips
          < performance.completed_trips && (
          <p className="dashboard-note">
            {performance.completed_trips
              - performance.measured_trips}{' '}
            completed trip(s) have no final arrival time
            and are not counted as on time or delayed.
          </p>
        )}
      </DashboardPanel>
    )
  }
  
  
  export function FuelPanel({ fuel, description }) {
    return (
      <DashboardPanel
        title="Fuel and mileage"
        description={description}
      >
        <dl className="dashboard-facts">
          <div>
            <dt>Fuel cost</dt>
            <dd>
              {formatNumber(fuel.total_fuel_cost, 2)}{' '}
              {fuel.currency}
            </dd>
          </div>
  
          <div>
            <dt>Distance</dt>
            <dd>{formatNumber(fuel.total_distance_km, 1)} km</dd>
          </div>
  
          <div>
            <dt>Average efficiency</dt>
            <dd>
              {fuel.log_count > 0
                ? `${formatNumber(fuel.average_efficiency_km_per_l, 2)} km/L`
                : '—'}
            </dd>
          </div>
  
          <div>
            <dt>Unusual logs</dt>
            <dd>
              {formatNumber(fuel.unusual_count)}
              {' '}of {formatNumber(fuel.log_count)}
            </dd>
          </div>
        </dl>
      </DashboardPanel>
    )
  }
  
  
  function tripArrival(trip) {
    if (trip.eta_status === 'arrived') return 'Arrived'
    if (trip.eta_status === 'waiting') return 'Not moving'
    if (trip.eta_status === 'not_started') return 'Not started'
  
    return formatDateTime(trip.eta_at)
  }
  
  
  export function TripsPanel({
    trips,
    total,
    showDriver = false,
  }) {
    return (
      <DashboardPanel
        title="Active trips"
        description={
          trips.length < total
            ? `Showing ${trips.length} of ${total}, delayed trips first.`
            : 'Dispatched trips, delayed trips first.'
        }
      >
        {trips.length === 0 ? (
          <p className="workspace-description">
            There are no active trips.
          </p>
        ) : (
          <div className="fleet-table-container">
            <table className="fleet-table dashboard-table">
              <thead>
                <tr>
                  <th>Vehicle</th>
                  {showDriver && <th>Driver</th>}
                  <th>Shift</th>
                  <th>Delivered</th>
                  <th>Weight used</th>
                  <th>Estimated arrival</th>
                </tr>
              </thead>
  
              <tbody>
                {trips.map((trip) => (
                  <tr
                    key={trip.trip_id}
                    className={
                      trip.is_delayed ? 'eta-row-delayed' : ''
                    }
                  >
                    <td>
                      <strong>{trip.vehicle_registration}</strong>
                    </td>
  
                    {showDriver && <td>{trip.driver_name}</td>}
  
                    <td>
                      {formatDateTime(trip.start_at)}
                      {' to '}
                      {formatDateTime(trip.end_at)}
                    </td>
  
                    <td>
                      {trip.delivered_count} of {trip.order_count}
                    </td>
  
                    <td>
                      {formatPercent(trip.weight_used_percent)}
                    </td>
  
                    <td>
                      {tripArrival(trip)}
  
                      {trip.is_delayed && (
                        <>
                          {' '}
                          <span className="eta-badge eta-badge-delayed">
                            Delayed
                            {trip.eta_delay_minutes > 0
                              && ` ${Math.round(trip.eta_delay_minutes)} min`}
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
    )
  }