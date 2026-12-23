import StatCard from '../../components/common/StatCard'
import { formatNumber } from '../../utils/formatters'

import ReportTable from './ReportTable'
import { formatReportTime } from './reportTime'


const COLUMNS = [
  {
    title: 'Trip completed',
    render: (row) => formatReportTime(row.completed_at),
  },
  {
    title: 'Vehicle',
    render: (row) => (
      <>
        <strong>{row.vehicle_registration}</strong>
        <span className="driver-field-hint">
          {row.vehicle_type}
        </span>
      </>
    ),
  },
  {
    title: 'Driver',
    render: (row) => row.driver_name,
  },
  {
    title: 'Distance',
    render: (row) => `${formatNumber(row.distance_km, 1)} km`,
  },
  {
    title: 'Fuel',
    render: (row) => `${formatNumber(row.fuel_litres, 2)} L`,
  },
  {
    title: 'Price per litre',
    render: (row) => (
      `${formatNumber(row.fuel_price_per_litre, 2)} ${row.currency}`
    ),
  },
  {
    title: 'Fuel cost',
    render: (row) => (
      <strong>
        {formatNumber(row.fuel_cost, 2)} {row.currency}
      </strong>
    ),
  },
  {
    title: 'Efficiency',
    render: (row) => (
      `${formatNumber(row.efficiency_km_per_l, 2)} km/L`
    ),
  },
  {
    title: 'Consumption',
    render: (row) => (
      <span
        className={
          row.is_unusual
            ? 'driver-ineligible'
            : 'driver-eligible'
        }
      >
        {row.is_unusual ? 'Unusual' : 'Normal'}
      </span>
    ),
  },
]


function FuelCostReport({ data }) {
  const { summary } = data

  return (
    <>
      <div className="stat-grid">
        <StatCard
          label="Total fuel cost"
          value={`${formatNumber(summary.total_fuel_cost, 2)} ${summary.currency}`}
          hint={`${summary.log_count} trip(s) with a fuel log`}
        />

        <StatCard
          label="Total fuel"
          value={`${formatNumber(summary.total_fuel_litres, 2)} L`}
        />

        <StatCard
          label="Total distance"
          value={`${formatNumber(summary.total_distance_km, 1)} km`}
        />

        <StatCard
          label="Average efficiency"
          value={
            summary.log_count > 0
              ? `${formatNumber(summary.average_efficiency_km_per_l, 2)} km/L`
              : '—'
          }
        />

        <StatCard
          label="Unusual logs"
          value={formatNumber(summary.unusual_count)}
          warning={summary.unusual_count > 0}
        />
      </div>

      <ReportTable
        columns={COLUMNS}
        rows={data.rows}
        emptyText="No fuel logs for trips completed in this period."
      />

      {data.trips_without_fuel_log > 0 && (
        <p className="dashboard-note">
          {data.trips_without_fuel_log} completed trip(s) in
          this period have no fuel log yet, so their cost is
          not included.
        </p>
      )}
    </>
  )
}


export default FuelCostReport