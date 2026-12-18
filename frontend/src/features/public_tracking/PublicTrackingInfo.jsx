import OrderStatusBadge from '../order_lifecycle/OrderStatusBadge'

import {
  delayText,
  etaSummary,
  formatTrackingTime,
} from './trackingFormat'


const STEPS = [
  { status: 'placed', label: 'Order placed' },
  { status: 'warehouse', label: 'At warehouse' },
  { status: 'out_for_delivery', label: 'Out for delivery' },
  { status: 'delivered', label: 'Delivered' },
]

const VEHICLE_STATUS_LABELS = {
  idle: 'Waiting to start',
  running: 'Moving',
  paused: 'Stopped for now',
  finished: 'Reached the last stop',
  stopped: 'Trip ended',
}


function TrackingSteps({ status }) {
  const current = STEPS.findIndex(
    (step) => step.status === status
  )

  return (
    <ol className="tracking-steps">
      {STEPS.map((step, index) => {
        let state = 'todo'

        if (index < current) state = 'done'
        if (index === current) state = 'current'

        return (
          <li
            key={step.status}
            className={`tracking-step tracking-step-${state}`}
          >
            <span className="tracking-step-dot">
              {index < current ? '✓' : index + 1}
            </span>

            <span>{step.label}</span>
          </li>
        )
      })}
    </ol>
  )
}


function PublicTrackingInfo({ tracking }) {
  const delivered = tracking.order_status === 'delivered'
  const delay = delayText(tracking.eta_delay_minutes)

  return (
    <div className="tracking-info">
      <div className="tracking-info-header">
        <div>
          <span className="tracking-label">Order</span>
          <strong className="tracking-reference">
            {tracking.reference_code}
          </strong>
        </div>

        <OrderStatusBadge status={tracking.order_status} />
      </div>

      <TrackingSteps status={tracking.order_status} />

      <div
        className={
          tracking.is_delayed
            ? 'tracking-eta tracking-eta-delayed'
            : 'tracking-eta'
        }
      >
        <span className="tracking-label">
          Latest update
        </span>

        <strong>{etaSummary(tracking)}</strong>

        {tracking.is_delayed && (
          <span className="eta-badge eta-badge-delayed">
            Running late
          </span>
        )}
      </div>

      {tracking.progress_percent !== null
        && tracking.progress_percent !== undefined && (
        <div className="tracking-progress">
          <div className="tracking-progress-labels">
            <span>Trip progress</span>
            <strong>{tracking.progress_percent}%</strong>
          </div>

          <div className="tracking-progress-track">
            <div
              className="tracking-progress-fill"
              style={{
                width: `${tracking.progress_percent}%`,
              }}
            />
          </div>
        </div>
      )}

      <dl className="tracking-details">
        <div>
          <dt>Placed</dt>
          <dd>{formatTrackingTime(tracking.placed_at)}</dd>
        </div>

        {!delivered && tracking.on_trip && (
          <>
            <div>
              <dt>Planned arrival</dt>
              <dd>
                {formatTrackingTime(
                  tracking.planned_arrival_at
                )}
              </dd>
            </div>

            <div>
              <dt>Compared with plan</dt>
              <dd>{delay || '—'}</dd>
            </div>

            <div>
              <dt>Distance left</dt>
              <dd>
                {tracking.eta_remaining_km === null
                  || tracking.eta_remaining_km === undefined
                  ? '—'
                  : `${tracking.eta_remaining_km} km`}
              </dd>
            </div>

            <div>
              <dt>Vehicle</dt>
              <dd>
                {VEHICLE_STATUS_LABELS[tracking.vehicle_status]
                  || 'Not started'}
              </dd>
            </div>

            <div>
              <dt>Last vehicle update</dt>
              <dd>
                {formatTrackingTime(
                  tracking.position_updated_at
                )}
              </dd>
            </div>
          </>
        )}

        {delivered && (
          <div>
            <dt>Delivered at</dt>
            <dd>
              {formatTrackingTime(tracking.delivered_at)}
            </dd>
          </div>
        )}
      </dl>
    </div>
  )
}


export default PublicTrackingInfo