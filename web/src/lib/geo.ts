export const EARTH_RADIUS_KM = 6371.0088;

export function haversineKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const toRad = (d: number) => (d * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const p1 = toRad(lat1);
  const p2 = toRad(lat2);
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(p1) * Math.cos(p2) * Math.sin(dLon / 2) * Math.sin(dLon / 2);
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.min(1, Math.sqrt(a)));
}

export function bearingDeg(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const toRad = (d: number) => (d * Math.PI) / 180;
  const toDeg = (r: number) => (r * 180) / Math.PI;
  const p1 = toRad(lat1);
  const p2 = toRad(lat2);
  const dLon = toRad(lon2 - lon1);
  const y = Math.sin(dLon) * Math.cos(p2);
  const x = Math.cos(p1) * Math.sin(p2) - Math.sin(p1) * Math.cos(p2) * Math.cos(dLon);
  return (toDeg(Math.atan2(y, x)) + 360) % 360;
}

export function cardinalLabel(deg: number): string {
  const dirs = ['N', 'NE', 'E', 'SE', 'S', 'SO', 'O', 'NO'];
  return dirs[Math.round(deg / 45) % 8];
}

export function foldText(value: string): string {
  return (value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .trim();
}

const COORDS_RE = /^\s*([+-]?\d{1,2}(?:[.,]\d+)?)\s*([NS])?\s*[,;\s]\s*([+-]?\d{1,3}(?:[.,]\d+)?)\s*([EW])?\s*$/i;
const LOCATOR_RE = /^[A-R]{2}[0-9]{2}(?:[A-X]{2}(?:[0-9]{2})?)?$/;

export function parseCoordinates(raw: string): { lat: number; lon: number } | null {
  const m = COORDS_RE.exec(raw || '');
  if (!m) return null;
  let lat = Number(m[1].replace(',', '.'));
  let lon = Number(m[3].replace(',', '.'));
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;
  if (m[2]) lat = m[2].toUpperCase() === 'S' ? -Math.abs(lat) : Math.abs(lat);
  if (m[4]) lon = m[4].toUpperCase() === 'W' ? -Math.abs(lon) : Math.abs(lon);
  if (lat < -90 || lat > 90 || lon < -180 || lon > 180) return null;
  return { lat: Number(lat.toFixed(6)), lon: Number(lon.toFixed(6)) };
}

export function locatorToLatLon(raw: string): { lat: number; lon: number; locator: string } | null {
  const loc = (raw || '').trim().toUpperCase();
  if ((loc.length !== 4 && loc.length !== 6 && loc.length !== 8) || !LOCATOR_RE.test(loc)) {
    return null;
  }
  let lon = -180 + (loc.charCodeAt(0) - 65) * 20 + Number(loc[2]) * 2;
  let lat = -90 + (loc.charCodeAt(1) - 65) * 10 + Number(loc[3]) * 1;
  let lonStep = 2;
  let latStep = 1;

  if (loc.length >= 6) {
    lon += (loc.charCodeAt(4) - 65) * (2 / 24);
    lat += (loc.charCodeAt(5) - 65) * (1 / 24);
    lonStep = 2 / 24;
    latStep = 1 / 24;
  }
  if (loc.length === 8) {
    lon += Number(loc[6]) * (lonStep / 10);
    lat += Number(loc[7]) * (latStep / 10);
    lonStep /= 10;
    latStep /= 10;
  }
  return {
    lat: Number((lat + latStep / 2).toFixed(6)),
    lon: Number((lon + lonStep / 2).toFixed(6)),
    locator: loc,
  };
}

export interface PlaceSuggestion {
  label: string;
  name: string;
  region?: string;
  country_code?: string;
  lat: number;
  lon: number;
  kind: 'coordinates' | 'locator' | 'city' | 'repeater_place';
}

interface BuiltinCity {
  name: string;
  region: string;
  cc: string;
  lat: number;
  lon: number;
  alts?: string[];
}

export const BUILTIN_CITIES: BuiltinCity[] = [
  { name: 'Madrid', region: 'Madrid', cc: 'ES', lat: 40.4168, lon: -3.7038 },
  { name: 'Barcelona', region: 'Barcelona', cc: 'ES', lat: 41.3874, lon: 2.1686 },
  { name: 'Valencia', region: 'Valencia', cc: 'ES', lat: 39.4699, lon: -0.3763, alts: ['València'] },
  { name: 'Sevilla', region: 'Sevilla', cc: 'ES', lat: 37.3891, lon: -5.9845, alts: ['Seville'] },
  { name: 'Zaragoza', region: 'Zaragoza', cc: 'ES', lat: 41.6488, lon: -0.8891 },
  { name: 'Málaga', region: 'Málaga', cc: 'ES', lat: 36.7213, lon: -4.4214 },
  { name: 'Murcia', region: 'Murcia', cc: 'ES', lat: 37.9922, lon: -1.1307 },
  { name: 'Palma', region: 'Illes Balears', cc: 'ES', lat: 39.5696, lon: 2.6502, alts: ['Palma de Mallorca', 'Mallorca'] },
  { name: 'Las Palmas de Gran Canaria', region: 'Las Palmas', cc: 'ES', lat: 28.1235, lon: -15.4363, alts: ['Gran Canaria'] },
  { name: 'Santa Cruz de Tenerife', region: 'Tenerife', cc: 'ES', lat: 28.4636, lon: -16.2518, alts: ['Tenerife'] },
  { name: 'Bilbao', region: 'Bizkaia', cc: 'ES', lat: 43.263, lon: -2.935, alts: ['Bilbo'] },
  { name: 'Alicante', region: 'Alicante', cc: 'ES', lat: 38.3452, lon: -0.481, alts: ['Alacant'] },
  { name: 'Córdoba', region: 'Córdoba', cc: 'ES', lat: 37.8882, lon: -4.7794 },
  { name: 'Valladolid', region: 'Valladolid', cc: 'ES', lat: 41.6523, lon: -4.7245 },
  { name: 'Vigo', region: 'Pontevedra', cc: 'ES', lat: 42.2406, lon: -8.7207 },
  { name: 'Gijón', region: 'Asturias', cc: 'ES', lat: 43.5322, lon: -5.6611, alts: ['Xixón'] },
  { name: 'Oviedo', region: 'Asturias', cc: 'ES', lat: 43.3619, lon: -5.8494 },
  { name: 'A Coruña', region: 'A Coruña', cc: 'ES', lat: 43.3623, lon: -8.4115, alts: ['La Coruña', 'Coruña'] },
  { name: 'Granada', region: 'Granada', cc: 'ES', lat: 37.1773, lon: -3.5986 },
  { name: 'Santander', region: 'Cantabria', cc: 'ES', lat: 43.4623, lon: -3.8099 },
  { name: 'Pamplona', region: 'Navarra', cc: 'ES', lat: 42.8125, lon: -1.6458, alts: ['Iruña'] },
  { name: 'Donostia / San Sebastián', region: 'Gipuzkoa', cc: 'ES', lat: 43.3183, lon: -1.9812, alts: ['San Sebastián', 'Donostia'] },
  { name: 'Salamanca', region: 'Salamanca', cc: 'ES', lat: 40.9701, lon: -5.6635 },
  { name: 'Burgos', region: 'Burgos', cc: 'ES', lat: 42.3439, lon: -3.6969 },
  { name: 'León', region: 'León', cc: 'ES', lat: 42.5987, lon: -5.5671 },
  { name: 'Castellón de la Plana', region: 'Castellón', cc: 'ES', lat: 39.9864, lon: -0.0513, alts: ['Castelló'] },
  { name: 'Toledo', region: 'Toledo', cc: 'ES', lat: 39.8628, lon: -4.0273 },
  { name: 'Lisboa', region: 'Lisboa', cc: 'PT', lat: 38.7223, lon: -9.1393, alts: ['Lisbon'] },
  { name: 'Porto', region: 'Porto', cc: 'PT', lat: 41.1579, lon: -8.6291, alts: ['Oporto'] },
  { name: 'Coimbra', region: 'Coimbra', cc: 'PT', lat: 40.2033, lon: -8.4103 },
  { name: 'Faro', region: 'Algarve', cc: 'PT', lat: 37.0194, lon: -7.9304 },
  { name: 'París', region: 'Île-de-France', cc: 'FR', lat: 48.8566, lon: 2.3522, alts: ['Paris'] },
  { name: 'Lyon', region: 'Auvergne-Rhône-Alpes', cc: 'FR', lat: 45.764, lon: 4.8357 },
  { name: 'Marsella', region: 'Provence', cc: 'FR', lat: 43.2965, lon: 5.3698, alts: ['Marseille'] },
  { name: 'Toulouse', region: 'Occitanie', cc: 'FR', lat: 43.6047, lon: 1.4442 },
  { name: 'Burdeos', region: 'Nouvelle-Aquitaine', cc: 'FR', lat: 44.8378, lon: -0.5792, alts: ['Bordeaux'] },
  { name: 'Londres', region: 'England', cc: 'GB', lat: 51.5072, lon: -0.1276, alts: ['London'] },
  { name: 'Roma', region: 'Lazio', cc: 'IT', lat: 41.9028, lon: 12.4964, alts: ['Rome'] },
  { name: 'Milán', region: 'Lombardia', cc: 'IT', lat: 45.4642, lon: 9.19, alts: ['Milano', 'Milan'] },
  { name: 'Berlín', region: 'Berlin', cc: 'DE', lat: 52.52, lon: 13.405, alts: ['Berlin'] },
  { name: 'Múnich', region: 'Bayern', cc: 'DE', lat: 48.1351, lon: 11.582, alts: ['München', 'Munich'] },
  { name: 'Viena', region: 'Wien', cc: 'AT', lat: 48.2082, lon: 16.3738, alts: ['Wien', 'Vienna'] },
  { name: 'Zúrich', region: 'Zürich', cc: 'CH', lat: 47.3769, lon: 8.5417, alts: ['Zürich', 'Zurich'] },
];

export function searchLocalPlaces(
  rawQuery: string,
  localRepeaters: Array<{ city?: string | null; region?: string | null; country_code?: string; lat: number; lon: number }> = [],
  countryFilter?: string,
  limit = 8,
): PlaceSuggestion[] {
  const raw = (rawQuery || '').trim();
  if (!raw) return [];

  const coords = parseCoordinates(raw);
  if (coords) {
    return [{
      label: `${coords.lat.toFixed(4)}, ${coords.lon.toFixed(4)}`,
      name: `${coords.lat.toFixed(4)}, ${coords.lon.toFixed(4)}`,
      lat: coords.lat,
      lon: coords.lon,
      kind: 'coordinates',
    }];
  }

  const loc = locatorToLatLon(raw);
  if (loc) {
    return [{
      label: `Locator ${loc.locator} (${loc.lat.toFixed(3)}, ${loc.lon.toFixed(3)})`,
      name: loc.locator,
      lat: loc.lat,
      lon: loc.lon,
      kind: 'locator',
    }];
  }

  const q = foldText(raw);
  if (q.length < 2) return [];
  const ccUpper = (countryFilter || '').trim().toUpperCase();

  const out: Array<{ rank: number; item: PlaceSuggestion }> = [];
  const seen = new Set<string>();

  for (const c of BUILTIN_CITIES) {
    if (ccUpper && c.cc !== ccUpper) continue;
    const fn = foldText(c.name);
    const fr = foldText(c.region);
    const falts = (c.alts || []).map(foldText);
    let rank = -1;
    if (fn === q || falts.includes(q)) rank = 0;
    else if (fn.startsWith(q) || falts.some((a) => a.startsWith(q))) rank = 1;
    else if (fn.includes(q) || falts.some((a) => a.includes(q)) || fr.startsWith(q)) rank = 2;
    if (rank >= 0) {
      const key = `${fn}|${c.cc}`;
      if (!seen.has(key)) {
        seen.add(key);
        out.push({
          rank,
          item: {
            label: c.region && foldText(c.region) !== fn ? `${c.name}, ${c.region} (${c.cc})` : `${c.name} (${c.cc})`,
            name: c.name,
            region: c.region,
            country_code: c.cc,
            lat: c.lat,
            lon: c.lon,
            kind: 'city',
          },
        });
      }
    }
  }

  // Agrupar lugares presentes en los bundles offline descargados
  const placeMap = new Map<string, { name: string; region: string; cc: string; latSum: number; lonSum: number; n: number }>();
  for (const r of localRepeaters) {
    const cc = (r.country_code || '').toUpperCase();
    if (ccUpper && cc !== ccUpper) continue;
    const name = (r.city || r.region || '').trim();
    if (!name) continue;
    const key = `${foldText(name)}|${cc}`;
    const prev = placeMap.get(key);
    if (prev) {
      prev.latSum += r.lat;
      prev.lonSum += r.lon;
      prev.n += 1;
    } else {
      placeMap.set(key, { name, region: (r.region || '').trim(), cc, latSum: r.lat, lonSum: r.lon, n: 1 });
    }
  }

  for (const p of placeMap.values()) {
    const fn = foldText(p.name);
    const fr = foldText(p.region);
    let rank = -1;
    if (fn === q || fr === q) rank = 0;
    else if (fn.startsWith(q) || fr.startsWith(q)) rank = 1;
    else if (fn.includes(q) || fr.includes(q)) rank = 2;
    if (rank < 0) continue;
    const key = `${foldText(p.name.split(',')[0])}|${p.cc}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({
      rank: rank + 3,
      item: {
        label: p.cc ? `${p.name} (${p.cc})` : p.name,
        name: p.name,
        region: p.region,
        country_code: p.cc,
        lat: Number((p.latSum / p.n).toFixed(5)),
        lon: Number((p.lonSum / p.n).toFixed(5)),
        kind: 'repeater_place',
      },
    });
  }

  out.sort((a, b) => a.rank - b.rank || a.item.name.localeCompare(b.item.name));
  return out.slice(0, limit).map((x) => x.item);
}
