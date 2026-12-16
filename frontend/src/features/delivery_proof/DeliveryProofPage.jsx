import { useEffect, useState } from 'react'

import { useAuth } from '../../context/auth'

import OrderStatusBadge from '../order_lifecycle/OrderStatusBadge'
import DeliveryProofForm from './DeliveryProofForm'

import {
  getDeliveryProofs,
  getPendingDeliveries,
  getProofError,
  getProofPhoto,
} from './deliveryProofApi'


const PAGE_SIZE = 10


function formatDateTime(value) {
  return value
    ? new Date(value).toLocaleString()
    : '—'
}


function formatSize(bytes) {
  if (bytes < 1024 * 1024) {
    return `${Math.max(1, Math.round(bytes / 1024))} KB`
  }

  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}


// Downloads the protected photo and shows it.
function ProofPhoto({ proof }) {
  const [photoUrl, setPhotoUrl] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    let url = ''

    async function loadPhoto() {
      try {
        const blob = await getProofPhoto(
          proof.id,
          controller.signal
        )

        url = URL.createObjectURL(blob)

        if (controller.signal.aborted) {
          URL.revokeObjectURL(url)
          return
        }

        setPhotoUrl(url)

      } catch (err) {
        if (!controller.signal.aborted) {
          setError(
            getProofError(
              err,
              'Unable to load the delivery photo.'
            )
          )
        }
      }
    }

    loadPhoto()

    return () => {
      controller.abort()

      if (url) {
        URL.revokeObjectURL(url)
      }
    }
  }, [proof.id])

  if (error) {
    return (
      <p className="notice notice-error" role="alert">
        {error}
      </p>
    )
  }

  if (!photoUrl) {
    return (
      <p className="proof-photo-loading">
        Loading photo...
      </p>
    )
  }

  return (
    <img
      className="proof-photo"
      src={photoUrl}
      alt={`Delivery proof for ${proof.order_reference}`}
    />
  )
}


function DeliveryProofPage() {
  const { user } = useAuth()

  const isDriver = user?.role === 'driver'

  const canView = [
    'admin',
    'dispatcher',
    'driver',
    'customer',
  ].includes(user?.role)

  // Driver: orders waiting for a photo.
  const [pending, setPending] = useState([])
  const [loadingPending, setLoadingPending] = useState(isDriver)
  const [orderToProve, setOrderToProve] = useState(null)

  // Everyone: stored proofs they may see.
  const [proofs, setProofs] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loadingProofs, setLoadingProofs] = useState(true)
  const [selectedProof, setSelectedProof] = useState(null)

  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [reloadKey, setReloadKey] = useState(0)


  useEffect(() => {
    if (!isDriver) return undefined

    const controller = new AbortController()

    async function loadPending() {
      try {
        const result = await getPendingDeliveries(
          controller.signal
        )

        if (!controller.signal.aborted) {
          setPending(result.items)
        }

      } catch (err) {
        if (!controller.signal.aborted) {
          setError(
            getProofError(
              err,
              'Unable to load your deliveries.'
            )
          )
        }

      } finally {
        if (!controller.signal.aborted) {
          setLoadingPending(false)
        }
      }
    }

    loadPending()

    return () => controller.abort()
  }, [isDriver, reloadKey])


  useEffect(() => {
    if (!canView) return undefined

    const controller = new AbortController()

    async function loadProofs() {
      try {
        const result = await getDeliveryProofs(
          {
            page,
            page_size: PAGE_SIZE,
          },
          controller.signal
        )

        if (!controller.signal.aborted) {
          setProofs(result.items)
          setTotal(result.total)
        }

      } catch (err) {
        if (!controller.signal.aborted) {
          setError(
            getProofError(
              err,
              'Unable to load delivery proofs.'
            )
          )
        }

      } finally {
        if (!controller.signal.aborted) {
          setLoadingProofs(false)
        }
      }
    }

    loadProofs()

    return () => controller.abort()
  }, [canView, page, reloadKey])


  function handleUploaded(proof) {
    setOrderToProve(null)
    setSelectedProof(proof)
    setError('')

    setSuccess(
      `Proof accepted. Order ${proof.order_reference} `
      + 'is now Delivered.'
    )

    setLoadingPending(true)
    setLoadingProofs(true)
    setPage(1)
    setReloadKey((old) => old + 1)
  }


  const totalPages = Math.max(
    1,
    Math.ceil(total / PAGE_SIZE)
  )


  if (!canView) {
    return (
      <section className="workspace-welcome">
        <h1 className="workspace-heading">
          Access restricted
        </h1>

        <p className="workspace-description">
          You do not have permission to view
          delivery proofs.
        </p>
      </section>
    )
  }


  return (
    <section className="proof-page">
      <header>
        <p className="workspace-eyebrow">
          DELIVERY OPERATIONS
        </p>

        <h1 className="workspace-heading">
          Delivery Proof
        </h1>

        <p className="workspace-description">
          {isDriver
            ? 'Upload a photo for each order you deliver. '
              + 'When the photo is accepted, the order is '
              + 'marked Delivered.'
            : 'Photos uploaded by drivers as proof that '
              + 'an order was delivered.'}
        </p>
      </header>

      {error && (
        <p className="notice notice-error" role="alert">
          {error}
        </p>
      )}

      {success && (
        <p className="notice notice-success" role="status">
          {success}
        </p>
      )}

      {isDriver && (
        <section className="fleet-panel">
          <div className="fleet-panel-header">
            <div>
              <h2>Waiting for delivery proof</h2>

              <p>
                Your orders that are Out for Delivery
              </p>
            </div>
          </div>

          {loadingPending ? (
            <p className="fleet-empty">
              Loading your deliveries...
            </p>

          ) : pending.length === 0 ? (
            <p className="fleet-empty">
              No orders are waiting for proof. Start a
              delivery in Assigned Orders first.
            </p>

          ) : (
            <div className="proof-pending-list">
              {pending.map((order) => (
                <article
                  key={order.id}
                  className={
                    `proof-pending-card ${
                      orderToProve?.id === order.id
                        ? 'is-selected'
                        : ''
                    }`
                  }
                >
                  <div>
                    <strong>{order.reference_code}</strong>

                    {order.is_rush && (
                      <small className="lifecycle-rush">
                        Rush delivery
                      </small>
                    )}

                    <p>{order.delivery_address}</p>
                  </div>

                  <button
                    type="button"
                    className="button button-primary"
                    onClick={() => {
                      setOrderToProve(order)
                      setSuccess('')
                      setError('')
                    }}
                  >
                    Upload proof
                  </button>
                </article>
              ))}
            </div>
          )}

          {orderToProve && (
            <DeliveryProofForm
              key={orderToProve.id}
              order={orderToProve}
              onUploaded={handleUploaded}
              onCancel={() => setOrderToProve(null)}
            />
          )}
        </section>
      )}

      <section className="fleet-panel">
        <div className="fleet-panel-header">
          <div>
            <h2>
              {isDriver
                ? 'My uploaded proofs'
                : user?.role === 'customer'
                  ? 'Proofs for my orders'
                  : 'Delivery proofs'}
            </h2>

            <p>
              {total} proof{total === 1 ? '' : 's'}
            </p>
          </div>
        </div>

        <div className="fleet-table-container">
          <table className="fleet-table">
            <thead>
              <tr>
                <th>Order</th>
                <th>Status</th>
                <th>Delivered at</th>
                <th>Photo</th>
                <th>Action</th>
              </tr>
            </thead>

            <tbody>
              {loadingProofs ? (
                <tr>
                  <td colSpan={5} className="fleet-empty">
                    Loading delivery proofs...
                  </td>
                </tr>

              ) : proofs.length === 0 ? (
                <tr>
                  <td colSpan={5} className="fleet-empty">
                    No delivery proofs yet.
                  </td>
                </tr>

              ) : (
                proofs.map((proof) => (
                  <tr key={proof.id}>
                    <td>
                      <strong>{proof.order_reference}</strong>
                    </td>

                    <td>
                      <OrderStatusBadge
                        status={proof.order_status}
                      />
                    </td>

                    <td>
                      {formatDateTime(
                        proof.delivered_at
                        || proof.uploaded_at
                      )}
                    </td>

                    <td>
                      {proof.content_type
                        .replace('image/', '')
                        .toUpperCase()}
                      {' · '}
                      {formatSize(proof.size_bytes)}
                    </td>

                    <td>
                      <button
                        type="button"
                        className="button button-outline"
                        onClick={() => setSelectedProof(proof)}
                      >
                        View photo
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="fleet-pagination">
          <span>
            Page {page} of {totalPages}
          </span>

          <div className="fleet-pagination-buttons">
            <button
              type="button"
              className="button button-outline"
              disabled={loadingProofs || page <= 1}
              onClick={() => {
                setLoadingProofs(true)
                setPage((old) => old - 1)
              }}
            >
              Previous
            </button>

            <button
              type="button"
              className="button button-outline"
              disabled={loadingProofs || page >= totalPages}
              onClick={() => {
                setLoadingProofs(true)
                setPage((old) => old + 1)
              }}
            >
              Next
            </button>
          </div>
        </div>
      </section>

      {selectedProof && (
        <section className="fleet-panel">
          <div className="fleet-panel-header">
            <div>
              <h2>Proof of delivery</h2>

              <p>{selectedProof.order_reference}</p>
            </div>

            <button
              type="button"
              className="button button-outline"
              onClick={() => setSelectedProof(null)}
            >
              Close
            </button>
          </div>

          <div className="proof-details">
            <ProofPhoto
              key={selectedProof.id}
              proof={selectedProof}
            />

            <dl>
              <dt>Order status</dt>
              <dd>
                <OrderStatusBadge
                  status={selectedProof.order_status}
                />
              </dd>

              <dt>Delivered at</dt>
              <dd>
                {formatDateTime(selectedProof.delivered_at)}
              </dd>

              <dt>Photo uploaded</dt>
              <dd>
                {formatDateTime(selectedProof.uploaded_at)}
              </dd>

              <dt>Trip</dt>
              <dd>
                {selectedProof.trip_id
                  .slice(-8)
                  .toUpperCase()}
              </dd>

              <dt>Original file</dt>
              <dd>
                {selectedProof.original_file_name || '—'}
              </dd>
            </dl>
          </div>
        </section>
      )}
    </section>
  )
}

export default DeliveryProofPage