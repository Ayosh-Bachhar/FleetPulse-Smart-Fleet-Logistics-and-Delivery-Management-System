import { useEffect, useRef, useState } from 'react'

import {
  MAX_PROOF_PHOTO_BYTES,
  PROOF_PHOTO_TYPES,
  getProofError,
  uploadDeliveryProof,
} from './deliveryProofApi'


function formatSize(bytes) {
  if (bytes < 1024 * 1024) {
    return `${Math.max(1, Math.round(bytes / 1024))} KB`
  }

  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}


// SRS F10 view: DeliveryProofForm.
// The assigned driver picks a photo and uploads it.
function DeliveryProofForm({ order, onUploaded, onCancel }) {
  const previewRef = useRef('')

  const [photo, setPhoto] = useState(null)
  const [previewUrl, setPreviewUrl] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)


  // Free the preview memory when the form closes.
  useEffect(() => {
    return () => {
      if (previewRef.current) {
        URL.revokeObjectURL(previewRef.current)
      }
    }
  }, [])


  // Remembers the chosen photo and its preview.
  function choosePhoto(file) {
    if (previewRef.current) {
      URL.revokeObjectURL(previewRef.current)
    }

    previewRef.current = file
      ? URL.createObjectURL(file)
      : ''

    setPreviewUrl(previewRef.current)
    setPhoto(file)
  }


  function handleFileChange(event) {
    const file = event.target.files?.[0] || null

    setError('')

    if (!file) {
      choosePhoto(null)
      return
    }

    // Quick checks here; the backend checks again.
    if (!PROOF_PHOTO_TYPES.includes(file.type)) {
      choosePhoto(null)
      setError('Choose a JPEG, PNG or WebP photo.')
      event.target.value = ''
      return
    }

    if (file.size > MAX_PROOF_PHOTO_BYTES) {
      choosePhoto(null)
      setError('The photo is larger than 5 MB.')
      event.target.value = ''
      return
    }

    choosePhoto(file)
  }


  async function handleSubmit(event) {
    event.preventDefault()

    if (!photo || busy) {
      if (!photo) {
        setError('Choose a photo to upload.')
      }
      return
    }

    const confirmed = window.confirm(
      `Upload this photo and mark order `
      + `${order.reference_code} as Delivered? `
      + 'This cannot be undone.'
    )

    if (!confirmed) return

    setBusy(true)
    setError('')

    try {
      const proof = await uploadDeliveryProof(
        order.id,
        photo
      )

      onUploaded(proof)

    } catch (err) {
      setError(
        getProofError(
          err,
          'Unable to upload the delivery proof.'
        )
      )

    } finally {
      setBusy(false)
    }
  }


  return (
    <form
      className="proof-form"
      onSubmit={handleSubmit}
    >
      <div className="proof-form-order">
        <span>Order</span>
        <strong>{order.reference_code}</strong>

        <span>Deliver to</span>
        <strong>{order.delivery_address}</strong>
      </div>

      <label className="field">
        Delivery photo

        <input
          type="file"
          className="form-input"
          accept={PROOF_PHOTO_TYPES.join(',')}
          capture="environment"
          onChange={handleFileChange}
          disabled={busy}
        />

        <span className="form-helper">
          JPEG, PNG or WebP, up to 5 MB. Take a clear photo
          of the parcel at the delivery address.
        </span>
      </label>

      {previewUrl && (
        <figure className="proof-preview">
          <img
            src={previewUrl}
            alt={`Delivery proof for ${order.reference_code}`}
          />

          <figcaption>
            {photo.name} · {formatSize(photo.size)}
          </figcaption>
        </figure>
      )}

      {error && (
        <p
          className="notice notice-error"
          role="alert"
        >
          {error}
        </p>
      )}

      <div className="proof-form-actions">
        <button
          type="button"
          className="button button-outline"
          onClick={onCancel}
          disabled={busy}
        >
          Cancel
        </button>

        <button
          type="submit"
          className="button button-primary"
          disabled={busy || !photo}
        >
          {busy
            ? 'Uploading...'
            : 'Upload proof and mark Delivered'}
        </button>
      </div>
    </form>
  )
}

export default DeliveryProofForm