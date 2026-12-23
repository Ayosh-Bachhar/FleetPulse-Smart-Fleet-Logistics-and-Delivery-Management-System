import { useState } from 'react'


const PAGE_SIZE = 10


// columns: [{ title, render: (row) => content }]
function ReportTable({
  columns,
  rows,
  emptyText,
  rowClassName = () => '',
}) {
  const [page, setPage] = useState(1)

  const totalPages = Math.max(
    1,
    Math.ceil(rows.length / PAGE_SIZE)
  )

  const visibleRows = rows.slice(
    (page - 1) * PAGE_SIZE,
    page * PAGE_SIZE
  )

  return (
    <>
      <div className="fleet-table-container">
        <table className="fleet-table report-table">
          <thead>
            <tr>
              {columns.map((column) => (
                <th key={column.title}>{column.title}</th>
              ))}
            </tr>
          </thead>

          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td
                  colSpan={columns.length}
                  className="fleet-empty"
                >
                  {emptyText}
                </td>
              </tr>
            ) : (
              visibleRows.map((row) => (
                <tr
                  key={row.trip_id}
                  className={rowClassName(row)}
                >
                  {columns.map((column) => (
                    <td key={column.title}>
                      {column.render(row)}
                    </td>
                  ))}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {totalPages > 1 && (
        <div className="fleet-pagination">
          <span>
            Page {page} of {totalPages}
          </span>

          <div className="fleet-pagination-buttons">
            <button
              className="button button-outline"
              type="button"
              disabled={page <= 1}
              onClick={() => setPage(page - 1)}
            >
              Previous
            </button>

            <button
              className="button button-outline"
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage(page + 1)}
            >
              Next
            </button>
          </div>
        </div>
      )}
    </>
  )
}


export default ReportTable