import { useEffect, useMemo } from 'react'
import { MapContainer, TileLayer, Marker, Popup, Circle, Polyline, Tooltip, useMap } from 'react-leaflet'
import L from 'leaflet'
import { haversineM } from '../types'

function pinIcon(color) {
  return L.divIcon({
    className: '',
    html: `<div class="pata-marker-pin" style="background:${color}"></div>`,
    iconSize: [18, 18],
    iconAnchor: [9, 16],
    popupAnchor: [0, -14],
  })
}

const RESOLVED_ICON = pinIcon('#6f9fc4')
const LANDMARK_ICON = pinIcon('#3dba8b')
const CANDIDATE_ICON = pinIcon('#8b96a5')

function FitBounds({ points, idle }) {
  const map = useMap()
  const key = `${idle ? 'idle' : 'live'}:${points.map((p) => p.join(',')).join('|')}`
  useEffect(() => {
    if (idle) {
      map.setView([22.9734, 78.6569], 5)
      return
    }
    if (points.length === 0) return
    if (points.length === 1) {
      map.setView(points[0], 15)
      return
    }
    map.fitBounds(L.latLngBounds(points).pad(0.28))
  }, [map, key, idle])
  return null
}

function InvalidateSize() {
  const map = useMap()
  useEffect(() => {
    const id = setTimeout(() => map.invalidateSize(), 180)
    const onResize = () => map.invalidateSize()
    window.addEventListener('resize', onResize)
    return () => {
      clearTimeout(id)
      window.removeEventListener('resize', onResize)
    }
  }, [map])
  return null
}

export default function MapPanel({
  resolved,
  landmarks,
  candidates,
  pinCentroid,
  selectedLandmarkId,
  theme,
}) {
  const tiles =
    theme === 'light'
      ? 'https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png'
      : 'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png'

  const center = useMemo(() => {
    if (resolved) return [resolved.latitude, resolved.longitude]
    if (landmarks.length > 0) return [landmarks[0].latitude, landmarks[0].longitude]
    if (pinCentroid) return [pinCentroid.latitude, pinCentroid.longitude]
    return [22.9734, 78.6569]
  }, [resolved, landmarks, pinCentroid])

  const allPoints = useMemo(() => {
    const pts = []
    if (resolved) pts.push([resolved.latitude, resolved.longitude])
    landmarks.forEach((lm) => pts.push([lm.latitude, lm.longitude]))
    candidates.forEach((c) => pts.push([c.coordinate.latitude, c.coordinate.longitude]))
    if (pinCentroid) pts.push([pinCentroid.latitude, pinCentroid.longitude])
    return pts.length ? pts : [[center[0], center[1]]]
  }, [resolved, landmarks, candidates, pinCentroid, center])

  const selectedLandmark = landmarks.find((lm) => lm.id === selectedLandmarkId)
  const idle = !resolved && landmarks.length === 0 && !pinCentroid

  return (
    <MapContainer
      key={theme}
      center={center}
      zoom={idle ? 5 : 13}
      scrollWheelZoom
      style={{ height: '100%', width: '100%', minHeight: 420 }}
    >
      <TileLayer
        attribution='&copy; OpenStreetMap contributors &copy; CARTO'
        url={tiles}
      />
      <InvalidateSize />
      <FitBounds points={allPoints} idle={idle} />

      {pinCentroid && (
        <Circle
          center={[pinCentroid.latitude, pinCentroid.longitude]}
          radius={900}
          pathOptions={{ color: '#d4a017', fillColor: '#d4a017', fillOpacity: 0.08, weight: 1 }}
        >
          <Tooltip permanent direction="top">Pincode area (approx.)</Tooltip>
        </Circle>
      )}

      {landmarks.map((lm) => (
        <Marker
          key={lm.id}
          position={[lm.latitude, lm.longitude]}
          icon={LANDMARK_ICON}
          opacity={selectedLandmarkId && lm.id !== selectedLandmarkId ? 0.55 : 1}
        >
          <Popup>
            <div>
              <strong>{lm.name}</strong>
              <br />
              OSM {lm.id} · {lm.category ?? 'poi'}
              <br />
              name match: {(lm.name_match_score * 100).toFixed(0)}%
              {lm.distance_from_context_m != null && (
                <>
                  <br />
                  {Math.round(lm.distance_from_context_m)} m from area context
                </>
              )}
            </div>
          </Popup>
        </Marker>
      ))}

      {candidates.map((cand) =>
        cand.id === 'resolved' ? null : (
          <Marker
            key={cand.id}
            position={[cand.coordinate.latitude, cand.coordinate.longitude]}
            icon={CANDIDATE_ICON}
            opacity={0.75}
          >
            <Popup>
              <strong>Candidate:</strong> {cand.label}
              <br />
              source: {cand.source} · score {cand.score}%
            </Popup>
          </Marker>
        )
      )}

      {resolved && (
        <Marker position={[resolved.latitude, resolved.longitude]} icon={RESOLVED_ICON}>
          <Popup>
            <strong>PATA resolution</strong>
            <br />
            {resolved.latitude.toFixed(5)}, {resolved.longitude.toFixed(5)}
          </Popup>
        </Marker>
      )}

      {resolved && selectedLandmark && (
        <Polyline
          positions={[
            [resolved.latitude, resolved.longitude],
            [selectedLandmark.latitude, selectedLandmark.longitude],
          ]}
          pathOptions={{ color: '#6f9fc4', dashArray: '4 6', weight: 2 }}
        >
          <Tooltip permanent direction="center">
            {Math.round(haversineM(resolved, selectedLandmark))} m to “{selectedLandmark.name}”
          </Tooltip>
        </Polyline>
      )}
    </MapContainer>
  )
}
