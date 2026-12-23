import { NavLink } from 'react-router-dom'


// One number on a dashboard. With "to", the card
// opens the page where the user can act on it.
function StatCard({
  label,
  value,
  hint,
  to,
  warning = false,
}) {
  const className = [
    'stat-card',
    warning ? 'is-warning' : '',
    to ? 'is-clickable' : '',
  ].join(' ')

  const content = (
    <>
      <span className="stat-card-label">
        {warning && (
          <span aria-hidden="true">⚠ </span>
        )}
        {label}
      </span>

      <strong className="stat-card-value">
        {value}
      </strong>

      {hint && (
        <span className="stat-card-hint">
          {hint}
        </span>
      )}
    </>
  )

  if (to) {
    return (
      <NavLink to={to} className={className}>
        {content}
      </NavLink>
    )
  }

  return (
    <div className={className}>
      {content}
    </div>
  )
}


export default StatCard