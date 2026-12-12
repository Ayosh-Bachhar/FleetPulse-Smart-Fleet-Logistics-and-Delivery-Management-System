// F7 view (SRS: LoadCheckPanel).
// Shows one capacity check result from the backend.
// It never calculates anything itself, so it always
// matches what F11 Dispatch will accept.


function formatNumber(value, digits = 2) {
  if (value === null || value === undefined) return '—'

  return Number(value).toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
}


function LoadMeter({
  label,
  total,
  limit,
  remaining,
  percent,
  withinLimit,
  unit,
  digits,
}) {
  const width = Math.min(percent ?? 0, 100)

  return (
    <div
      className={
        `capacity-meter ${withinLimit ? '' : 'is-over'}`
      }
    >
      <div className="capacity-meter-heading">
        <span>{label}</span>

        <strong>
          {limit === null
            ? 'Limit not set'
            : `${formatNumber(percent, 1)}% used`}
        </strong>
      </div>

      <div
        className="capacity-meter-track"
        role="progressbar"
        aria-label={`${label} used`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(width)}
      >
        <div
          className="capacity-meter-fill"
          style={{ width: `${width}%` }}
        />
      </div>

      <div className="capacity-meter-numbers">
        <span>
          Load {formatNumber(total, digits)} {unit}
        </span>

        <span>
          Limit {formatNumber(limit, digits)} {unit}
        </span>

        <span>
          {remaining !== null && remaining < 0
            ? `Over by ${formatNumber(-remaining, digits)} ${unit}`
            : `Remaining ${formatNumber(remaining, digits)} ${unit}`}
        </span>
      </div>
    </div>
  )
}


function CapacityCheckPanel({
  result,
  loading = false,
  error = '',
  showOrders = true,
}) {
  if (loading) {
    return (
      <div className="capacity-panel">
        <p className="capacity-muted">
          Checking capacity...
        </p>
      </div>
    )
  }

  if (error) {
    return (
      <p className="notice notice-error" role="alert">
        {error}
      </p>
    )
  }

  if (!result) return null

  return (
    <div
      className={
        `capacity-panel ${result.accepted
          ? 'is-accepted'
          : 'is-rejected'}`
      }
    >
      <div className="capacity-panel-header">
        <div>
          <h3>
            {result.vehicle_registration}
            {' · '}
            {result.vehicle_type}
          </h3>

          <p className="capacity-muted">
            {result.order_count}
            {' order'}
            {result.order_count === 1 ? '' : 's'}
            {result.trip_id ? ' on this trip' : ' selected'}
          </p>
        </div>

        <span
          className={
            `capacity-badge capacity-badge-${result.status}`
          }
        >
          {result.accepted ? 'Load accepted' : 'Load rejected'}
        </span>
      </div>

      <div className="capacity-meters">
        <LoadMeter
          label="Weight"
          total={result.total_weight_kg}
          limit={result.capacity_kg}
          remaining={result.remaining_weight_kg}
          percent={result.weight_used_percent}
          withinLimit={result.weight_within_limit}
          unit="kg"
          digits={2}
        />

        <LoadMeter
          label="Volume"
          total={result.total_volume_m3}
          limit={result.volume_capacity_m3}
          remaining={result.remaining_volume_m3}
          percent={result.volume_used_percent}
          withinLimit={result.volume_within_limit}
          unit="m³"
          digits={3}
        />
      </div>

      {result.reasons.length > 0 && (
        <ul className="capacity-reasons" role="alert">
          {result.reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      )}

      {showOrders && result.orders.length > 0 && (
        <div className="fleet-table-container">
          <table className="fleet-table">
            <thead>
              <tr>
                <th>Order</th>
                <th>Weight</th>
                <th>Volume</th>
              </tr>
            </thead>

            <tbody>
              {result.orders.map((order) => (
                <tr key={order.id}>
                  <td>
                    <strong>{order.reference_code}</strong>
                  </td>
                  <td>{formatNumber(order.weight_kg)} kg</td>
                  <td>{formatNumber(order.volume_m3, 3)} m³</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

export default CapacityCheckPanel