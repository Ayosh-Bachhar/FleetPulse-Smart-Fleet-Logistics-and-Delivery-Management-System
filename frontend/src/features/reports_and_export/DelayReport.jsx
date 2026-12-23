import StatCard from '../../components/common/StatCard'

import {
  formatNumber,
  formatPercent,
} from '../../utils/formatters'

import ReportTable from './ReportTable'
import { formatReportTime } from './reportTime'


const RESULTS = {
  on_time: {
    label: 'On time',
    className: 'eta-badge eta-badge-arrived',
  },
  delayed: {
    label: 'Delayed',
    className: 'eta-badge eta-badge-delayed',
  },
  not_measured: {
    label: 'Not measured',
    className: 'eta-badge eta-badge-not_started',
  },
}


function formatMinutes(value) {
  if (value === null || value === undefined) return '—'

  return `${formatNumber(value, 1)} min`
}


// Positive = late, negative = early.
function formatDelay(value) {
  if (value === null || value === undefined) return '—'
  if (value < 0) return `${formatMinutes(-value)} early`
  if (value > 0) return `${formatMinutes(value)} late`

  return 'Exactly on time'
}


const COLUMNS = [
  {
    title: 'Completed',
    render: (row) => formatReportTime(row.completed_at),
  },
  {
    title: 'Vehicle',
    render: (row) => (
      <strong>{row.vehicle_registration}</strong>
    ),
  },
  {
    title: 'Driver',
    render: (row) => row.driver_name,
  },
  {
    title: 'Orders',
    render: (row) => formatNumber(row.order_count),
  },
  {
    title: 'Planned arrival',
    render: (row) => formatReportTime(row.planned_arrival_at),
  },
  {
    title: 'Actual arrival',
    render: (row) => formatReportTime(row.arrived_at),
  },
  {
    title: 'Delay',
    render: (row) => formatDelay(row.delay_minutes),
  },
  {
    title: 'Result',
    render: (row) => (
      <span className={RESULTS[row.result].className}>
        {RESULTS[row.result].label}
      </span>
    ),
  },
  {
    title: 'GPS distance',
    render: (row) => (
      row.gps_distance_km === null
        ? '—'
        : `${formatNumber(row.gps_distance_km, 2)} km`
    ),
  },
]


function DelayReport({ data }) {
  const { performance } = data

  const notMeasured = (
    performance.completed_trips - performance.measured_trips
  )

  return (
    <>
      <div className="stat-grid">
        <StatCard
          label="Completed trips"
          value={formatNumber(performance.completed_trips)}
          hint={`${performance.measured_trips} measured`}
        />

        <StatCard
          label="Delayed trips"
          value={formatNumber(performance.delayed_trips)}
          warning={performance.delayed_trips > 0}
        />

        <StatCard
          label="On time"
          value={formatPercent(performance.on_time_percent)}
          hint={`${performance.on_time_trips} trip(s)`}
        />

        <StatCard
          label="Average delay"
          value={formatMinutes(data.average_delay_minutes)}
          hint="Delayed trips only"
        />

        <StatCard
          label="Longest delay"
          value={formatMinutes(data.longest_delay_minutes)}
        />
      </div>

      <ReportTable
        columns={COLUMNS}
        rows={data.rows}
        emptyText="No trips were completed in this period."
        rowClassName={(row) => (
          row.result === 'delayed' ? 'eta-row-delayed' : ''
        )}
      />

      <p className="dashboard-note">
        A trip is delayed when it reaches its last stop more
        than {data.delay_limit_minutes} minutes after the
        planned arrival.
        {notMeasured > 0 && (
          ` ${notMeasured} completed trip(s) never reached `
          + 'the last stop in the GPS simulation, so they '
          + 'are not counted as on time or delayed.'
        )}
      </p>
    </>
  )
}


export default DelayReport