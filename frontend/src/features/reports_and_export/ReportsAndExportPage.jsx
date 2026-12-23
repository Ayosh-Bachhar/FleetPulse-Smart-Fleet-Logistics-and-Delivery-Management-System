import { useEffect, useState } from 'react'

import { useAuth } from '../../context/auth'

import DelayReport from './DelayReport'
import FuelCostReport from './FuelCostReport'
import {
  downloadReportCsv,
  getReport,
} from './reportsAndExportApi'
import { bangladeshDay } from './reportTime'


const REPORTS = {
  delays: {
    title: 'Delivery delays',
    description:
      'Completed trips and their final delay, newest first.',
    component: DelayReport,
  },
  'fuel-costs': {
    title: 'Fuel costs',
    description:
      'Fuel logs of completed trips, newest first.',
    component: FuelCostReport,
  },
}


function errorMessage(error, fallback) {
  const detail = error.response?.data?.detail

  return typeof detail === 'string'
    ? detail
    : fallback
}


function ReportsAndExportPage() {
  const { user } = useAuth()

  const isStaff = (
    user?.role === 'admin'
    || user?.role === 'dispatcher'
  )

  const [reportName, setReportName] = useState('delays')

  // The dates in the form.
  const [dateFrom, setDateFrom] = useState(
    () => bangladeshDay(29)
  )
  const [dateTo, setDateTo] = useState(
    () => bangladeshDay()
  )

  // The dates of the report on the screen. The CSV uses
  // these too, so both always contain the same data.
  const [period, setPeriod] = useState(() => ({
    date_from: dateFrom,
    date_to: dateTo,
  }))

  const [report, setReport] = useState(null)
  const [error, setError] = useState('')
  const [exporting, setExporting] = useState(false)


  useEffect(() => {
    if (!isStaff) return

    const controller = new AbortController()

    async function loadReport() {
      setReport(null)
      setError('')

      try {
        const data = await getReport(
          reportName,
          period,
          controller.signal
        )

        if (!controller.signal.aborted) {
          setReport({ name: reportName, data })
        }

      } catch (err) {
        if (!controller.signal.aborted) {
          setError(
            errorMessage(err, 'Unable to load the report.')
          )
        }
      }
    }

    loadReport()

    return () => controller.abort()
  }, [isStaff, reportName, period])


  function handleSubmit(event) {
    event.preventDefault()

    setPeriod({
      date_from: dateFrom,
      date_to: dateTo,
    })
  }


  async function handleExport() {
    setExporting(true)
    setError('')

    try {
      await downloadReportCsv(reportName, period)
    } catch {
      setError('Unable to export the CSV file. Try again.')
    } finally {
      setExporting(false)
    }
  }


  if (!isStaff) {
    return (
      <section className="workspace-welcome">
        <h1 className="workspace-heading">
          Access restricted
        </h1>

        <p className="workspace-description">
          Reports are available to Admin and Dispatcher
          accounts.
        </p>
      </section>
    )
  }


  const current = REPORTS[reportName]

  // Never show the old report under the new title.
  const ready = report?.name === reportName
  const Report = current.component

  return (
    <section className="dashboard-page">
      <header>
        <p className="workspace-eyebrow">
          REPORTS AND EXPORT
        </p>

        <h1 className="workspace-heading">
          Reports
        </h1>

        <p className="workspace-description">
          Review delivery delays and fuel costs for any
          period, and export the same data as a CSV file.
        </p>
      </header>

      <div className="report-controls">
        <div
          className="report-switch"
          role="group"
          aria-label="Choose a report"
        >
          {Object.entries(REPORTS).map(([name, item]) => (
            <button
              key={name}
              type="button"
              className={`button ${
                name === reportName
                  ? 'button-primary'
                  : 'button-outline'
              }`}
              aria-pressed={name === reportName}
              onClick={() => setReportName(name)}
            >
              {item.title}
            </button>
          ))}
        </div>

        <form
          className="report-period"
          onSubmit={handleSubmit}
        >
          <label>
            From
            <input
              className="form-input"
              type="date"
              required
              max={dateTo}
              value={dateFrom}
              onChange={(event) =>
                setDateFrom(event.target.value)
              }
            />
          </label>

          <label>
            To
            <input
              className="form-input"
              type="date"
              required
              min={dateFrom}
              value={dateTo}
              onChange={(event) =>
                setDateTo(event.target.value)
              }
            />
          </label>

          <button
            className="button button-outline"
            type="submit"
          >
            Show report
          </button>
        </form>
      </div>

      {error && (
        <p className="notice notice-error" role="alert">
          {error}
        </p>
      )}

      <section className="fleet-panel report-panel">
        <div className="fleet-panel-header">
          <div>
            <h2>{current.title}</h2>
            <p>
              {period.date_from} to {period.date_to}
              {' '}(Bangladesh time). {current.description}
            </p>
          </div>

          <button
            className="button button-primary"
            type="button"
            disabled={!ready || exporting}
            onClick={handleExport}
          >
            {exporting ? 'Exporting...' : 'Export CSV'}
          </button>
        </div>

        {ready ? (
          <Report data={report.data} />
        ) : (
          !error && (
            <p className="workspace-description">
              Loading report...
            </p>
          )
        )}
      </section>
    </section>
  )
}


export default ReportsAndExportPage