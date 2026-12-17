import { useEffect, useRef } from 'react'

import L from 'leaflet'
import 'leaflet/dist/leaflet.css'


// Dhaka, used until a trip is drawn.
const DEFAULT_CENTER = [23.8103, 90.4125]
const DEFAULT_ZOOM = 12

const ON_TIME_COLOR = '#385d91'
const DELAYED_COLOR = '#c0392b'

const STOP_LABELS = {
  pickup: 'Pickup',
  delivery: 'Delivery',
}


// Popup text is built with textContent, so an address
// typed by a customer can never inject HTML.
function popupContent(title, lines) {
  const box = document.createElement('div')
  box.className = 'map-popup'

  const heading = document.createElement('strong')
  heading.textContent = title
  box.appendChild(heading)

  lines
    .filter(Boolean)
    .forEach((line) => {
      const row = document.createElement('span')
      row.textContent = line
      box.appendChild(row)
    })

  return box
}


function stopIcon(stop) {
  return L.divIcon({
    className: 'map-stop-icon',
    html: (
      `<span class="map-stop map-stop-${stop.kind}">`
      + `${stop.sequence}</span>`
    ),
    iconSize: [28, 28],
    iconAnchor: [14, 14],
    popupAnchor: [0, -14],
  })
}


function vehicleIcon(delayed) {
  const state = delayed
    ? 'map-vehicle-delayed'
    : 'map-vehicle-on-time'

  return L.divIcon({
    className: 'map-vehicle-icon',
    html: `<span class="map-vehicle ${state}"></span>`,
    iconSize: [26, 26],
    iconAnchor: [13, 13],
    popupAnchor: [0, -13],
  })
}


function vehicleLines(trip) {
  const vehicle = trip.vehicle

  return [
    `Driver: ${trip.driver_name}`,
    `GPS: ${vehicle.gps_status.replace('_', ' ')}`,
    `Progress: ${vehicle.progress_percent}%`,
    `Remaining: ${vehicle.remaining_route_km} km`,
    trip.is_delayed ? 'Delayed (ETA service)' : '',
  ]
}


function TrackingMap({
  trips,
  selectedTrip,
  onSelectTrip,
}) {
  const containerRef = useRef(null)
  const mapRef = useRef(null)
  const layerRef = useRef(null)
  const fittedKeyRef = useRef('')
  const onSelectRef = useRef(onSelectTrip)


  useEffect(() => {
    onSelectRef.current = onSelectTrip
  }, [onSelectTrip])


  // Create the Leaflet map once.
  useEffect(() => {
    const map = L.map(containerRef.current, {
      center: DEFAULT_CENTER,
      zoom: DEFAULT_ZOOM,
    })

    L.tileLayer(
      'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
      {
        maxZoom: 19,
        attribution: (
          '&copy; <a href="https://www.openstreetmap.org/copyright">'
          + 'OpenStreetMap</a> contributors'
        ),
      }
    ).addTo(map)

    layerRef.current = L.layerGroup().addTo(map)
    mapRef.current = map

    return () => {
      map.remove()
      mapRef.current = null
      layerRef.current = null
      fittedKeyRef.current = ''
    }
  }, [])


  // Redraw markers and the route whenever data changes.
  useEffect(() => {
    const map = mapRef.current
    const layer = layerRef.current

    if (!map || !layer) return

    layer.clearLayers()

    const selectedId = selectedTrip?.trip_id

    // Vehicles of the other trips.
    const otherPoints = []

    trips.forEach((trip) => {
      if (!trip.vehicle || trip.trip_id === selectedId) {
        return
      }

      const point = [
        trip.vehicle.latitude,
        trip.vehicle.longitude,
      ]

      otherPoints.push(point)

      const color = trip.is_delayed
        ? DELAYED_COLOR
        : ON_TIME_COLOR

      L.circleMarker(point, {
        radius: 9,
        color: '#ffffff',
        weight: 2,
        fillColor: color,
        fillOpacity: 0.95,
      })
        .bindTooltip(
          trip.is_delayed
            ? `${trip.vehicle_registration} (Delayed)`
            : trip.vehicle_registration
        )
        .on('click', () => {
          onSelectRef.current?.(trip.trip_id)
        })
        .addTo(layer)
    })

    if (selectedTrip) {
      const color = selectedTrip.is_delayed
        ? DELAYED_COLOR
        : ON_TIME_COLOR

      // The F12/F13 route.
      const routeLine = L.polyline(
        selectedTrip.route_points,
        {
          color,
          weight: 5,
          opacity: 0.8,
          dashArray: selectedTrip.is_delayed
            ? '10 8'
            : null,
        }
      ).addTo(layer)

      // The stops, numbered in route order.
      selectedTrip.stops.forEach((stop) => {
        L.marker(
          [stop.latitude, stop.longitude],
          { icon: stopIcon(stop) }
        )
          .bindPopup(
            popupContent(
              `${stop.sequence}. ${STOP_LABELS[stop.kind]}`,
              [
                stop.address,
                stop.order_reference
                  ? `Order: ${stop.order_reference}`
                  : '',
                stop.order_status
                  ? `Status: ${stop.order_status.replaceAll('_', ' ')}`
                  : '',
              ]
            )
          )
          .addTo(layer)
      })

      // The simulated vehicle (F14).
      if (selectedTrip.vehicle) {
        L.marker(
          [
            selectedTrip.vehicle.latitude,
            selectedTrip.vehicle.longitude,
          ],
          {
            icon: vehicleIcon(selectedTrip.is_delayed),
            zIndexOffset: 1000,
          }
        )
          .bindPopup(
            popupContent(
              selectedTrip.vehicle_registration,
              vehicleLines(selectedTrip)
            )
          )
          .addTo(layer)
      }

      // Zoom to the route once per selected trip, so
      // the 5-second refresh does not undo the user's
      // own zoom and panning.
      if (fittedKeyRef.current !== selectedTrip.trip_id) {
        map.fitBounds(routeLine.getBounds(), {
          padding: [40, 40],
        })

        fittedKeyRef.current = selectedTrip.trip_id
      }

      return
    }

    // Overview: zoom once to all vehicles.
    if (
      otherPoints.length > 0
      && fittedKeyRef.current !== 'overview'
    ) {
      map.fitBounds(L.latLngBounds(otherPoints), {
        padding: [60, 60],
        maxZoom: 14,
      })

      fittedKeyRef.current = 'overview'
    }
  }, [trips, selectedTrip])


  return (
    <div
      ref={containerRef}
      className="tracking-map"
      role="region"
      aria-label="Trip map"
    />
  )
}


export default TrackingMap