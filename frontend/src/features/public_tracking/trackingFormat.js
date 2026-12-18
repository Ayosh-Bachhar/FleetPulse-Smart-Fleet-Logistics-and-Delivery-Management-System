// F17 - Text helpers shared by the public tracking
// page and the customer's Order Tracking page.

export function formatTrackingTime(value) {
  if (!value) return '—'

  return new Date(value).toLocaleString()
}


export function delayText(minutes) {
  if (minutes === null || minutes === undefined) {
    return null
  }

  const rounded = Math.round(Math.abs(minutes))

  if (rounded === 0) return 'On time'

  return minutes > 0
    ? `${rounded} min later than planned`
    : `${rounded} min earlier than planned`
}


// One short sentence about the ETA.
export function etaSummary(tracking) {
  if (tracking.order_status === 'delivered') {
    return `Delivered ${formatTrackingTime(tracking.delivered_at)}`
  }

  if (!tracking.on_trip) {
    return 'ETA is shown once the order is on a delivery trip.'
  }

  if (tracking.eta_status === 'not_started') {
    return 'The delivery trip has not started yet.'
  }

  if (tracking.eta_status === 'waiting') {
    return 'The vehicle is not moving. ETA will update '
      + 'when it moves again.'
  }

  if (tracking.eta_status === 'arrived') {
    return 'The vehicle has reached its last stop.'
  }

  return `Estimated arrival ${formatTrackingTime(tracking.eta_at)}`
}