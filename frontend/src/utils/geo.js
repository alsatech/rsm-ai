/**
 * Ray casting: ¿el punto (lat, lng) cae dentro del polígono?
 * poligono: array de [lat, lng] (mismo formato que CERCAS_RANCHO).
 */
export function puntoDentroDePoligono(lat, lng, poligono) {
  let dentro = false
  for (let i = 0, j = poligono.length - 1; i < poligono.length; j = i++) {
    const [latI, lngI] = poligono[i]
    const [latJ, lngJ] = poligono[j]
    const cruza =
      lngI > lng !== lngJ > lng &&
      lat < ((latJ - latI) * (lng - lngI)) / (lngJ - lngI) + latI
    if (cruza) dentro = !dentro
  }
  return dentro
}

const METROS_POR_GRADO = 111320

// Posición en metros de (lat, lng) respecto a un origen. Aproximación plana, suficiente a escala del rancho.
function aMetros(lat, lng, [latOrigen, lngOrigen]) {
  const escalaLng = Math.cos((latOrigen * Math.PI) / 180)
  return [(lng - lngOrigen) * METROS_POR_GRADO * escalaLng, (lat - latOrigen) * METROS_POR_GRADO]
}

export function distanciaMetros(a, b) {
  return Math.hypot(...aMetros(b[0], b[1], a))
}

/** Distancia en metros del punto [lat, lng] al tramo más cercano de una línea de [lat, lng]. */
export function distanciaALinea(punto, linea) {
  let minima = Infinity
  for (let i = 1; i < linea.length; i++) {
    const [ax, ay] = aMetros(linea[i - 1][0], linea[i - 1][1], punto)
    const [bx, by] = aMetros(linea[i][0], linea[i][1], punto)
    const dx = bx - ax
    const dy = by - ay
    const largo = dx * dx + dy * dy
    const t = largo ? Math.max(0, Math.min(1, -(ax * dx + ay * dy) / largo)) : 0
    minima = Math.min(minima, Math.hypot(ax + t * dx, ay + t * dy))
  }
  return minima
}
