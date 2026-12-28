import { foldText } from './geo';

export interface IaruChannel {
  code: string;         // ej. "RV48", "RU692"
  legacy: string | null; // ej. "R0", "R0X", "R70" o null
  label: string;        // ej. "R0 · RV48", "RV46", "R70 · RU692"
}

export interface RepeaterLike {
  callsign?: string | null;
  base_callsign?: string | null;
  city?: string | null;
  region?: string | null;
  locator?: string | null;
  country_code?: string | null;
  band?: string | null;
  rx?: number | null;
  rx_freq_mhz?: number | null;
  tx?: number | null;
  tx_freq_mhz?: number | null;
  offset?: number | null;
  offset_mhz?: number | null;
  duplex?: string | null;
  echolink_type?: string | null;
  echolink_node?: number | null;
  dmr_id?: number | null;
  modes?: string[] | null;
  notes?: string | null;
  channel?: string | null;
  channel_code?: string | null;
  channel_legacy?: string | null;
}

const GRID_STEP_HZ = 12_500;
const GRID_TOL_HZ = 500;
const OFFSET_TOL_MHZ = 0.002;

const CHANNEL_QUERY_RE = /^\s*(?:(RV|RU)\s*-?\s*(\d{2,3})|R\s*-?\s*(\d{1,3})(X)?)\s*$/i;
const FREQ_QUERY_RE = /^\s*(\d{2,4}(?:[.,]\d{1,4})?)\s*(?:mhz)?\s*$/i;
const CALLSIGN_VALID_RE = /^[A-Z0-9]{1,3}[0-9][A-Z]{1,4}$/;

export function rxOf(r: RepeaterLike): number {
  return Number(r.rx_freq_mhz ?? r.rx ?? 0);
}

export function txOf(r: RepeaterLike): number | null {
  const v = r.tx_freq_mhz ?? r.tx;
  return v != null && Number(v) > 0 ? Number(v) : null;
}

export function offsetOf(r: RepeaterLike): number {
  const v = r.offset_mhz ?? r.offset;
  return v != null && Number.isFinite(Number(v)) ? Number(v) : 0;
}

export function computeIaruChannel(r: RepeaterLike): IaruChannel | null {
  const duplex = String(r.duplex || '').trim();
  if (duplex !== '-') return null;
  if (String(r.echolink_type || '').trim().toUpperCase() === 'L') return null;

  const rx = rxOf(r);
  const off = offsetOf(r);
  if (!Number.isFinite(rx) || rx <= 0) return null;

  const rxHz = Math.round(rx * 1_000_000);

  // 2 m: 145.5750 – 145.7875 MHz, paso 12.5 kHz, offset estándar -600 kHz
  if (rxHz >= 145_575_000 - GRID_TOL_HZ && rxHz <= 145_787_500 + GRID_TOL_HZ) {
    if (Math.abs(off - -0.6) > OFFSET_TOL_MHZ) return null;
    const delta = rxHz - 145_000_000;
    const rvNum = Math.round(delta / GRID_STEP_HZ);
    if (rvNum < 46 || rvNum > 63) return null;
    if (Math.abs(delta - rvNum * GRID_STEP_HZ) > GRID_TOL_HZ) return null;
    const code = `RV${rvNum}`;
    let legacy: string | null = null;
    if (rvNum >= 48 && rvNum <= 63) {
      const idx = Math.floor((rvNum - 48) / 2);
      legacy = rvNum % 2 === 0 ? `R${idx}` : `R${idx}X`;
    }
    return { code, legacy, label: legacy ? `${legacy} · ${code}` : code };
  }

  // 70 cm: 438.0000 – 439.9875 MHz, paso 12.5 kHz, offset estándar -7.6 MHz
  if (rxHz >= 438_000_000 - GRID_TOL_HZ && rxHz <= 439_987_500 + GRID_TOL_HZ) {
    if (Math.abs(off - -7.6) > OFFSET_TOL_MHZ) return null;
    const delta = rxHz - 430_000_000;
    const ruNum = Math.round(delta / GRID_STEP_HZ);
    if (ruNum < 640 || ruNum > 799) return null;
    if (Math.abs(delta - ruNum * GRID_STEP_HZ) > GRID_TOL_HZ) return null;
    const code = `RU${ruNum}`;
    let legacy: string | null = null;
    if (ruNum >= 692 && ruNum <= 754 && ruNum % 2 === 0) {
      legacy = `R${70 + (ruNum - 692) / 2}`;
    }
    return { code, legacy, label: legacy ? `${legacy} · ${code}` : code };
  }

  return null;
}

export function parseChannelQuery(query: string): { rx: number; offset: number } | null {
  const m = CHANNEL_QUERY_RE.exec(query || '');
  if (!m) return null;
  const [, prefix, numStr, rNumStr, xFlag] = m;
  if (prefix) {
    const p = prefix.toUpperCase();
    const n = Number(numStr);
    if (p === 'RV' && n >= 46 && n <= 63) {
      return { rx: Number((145 + n * 0.0125).toFixed(6)), offset: -0.6 };
    }
    if (p === 'RU' && n >= 640 && n <= 799) {
      return { rx: Number((430 + n * 0.0125).toFixed(6)), offset: -7.6 };
    }
    return null;
  }
  const rNum = Number(rNumStr);
  if (rNum >= 0 && rNum <= 7) {
    const rv = 48 + rNum * 2 + (xFlag ? 1 : 0);
    return { rx: Number((145 + rv * 0.0125).toFixed(6)), offset: -0.6 };
  }
  if (!xFlag && rNum >= 70 && rNum <= 101) {
    const ru = 692 + (rNum - 70) * 2;
    return { rx: Number((430 + ru * 0.0125).toFixed(6)), offset: -7.6 };
  }
  return null;
}

export function matchesRepeaterQuery(r: RepeaterLike, rawQuery: string): boolean {
  const q = (rawQuery || '').trim();
  if (!q) return true;

  // 1. Búsqueda exacta por canal IARU (R0, R0X, RV48, RU692, R70...)
  const chParsed = parseChannelQuery(q);
  if (chParsed) {
    const ch = computeIaruChannel(r);
    if (!ch) return false;
    return Math.abs(rxOf(r) - chParsed.rx) <= 0.0005 && Math.abs(offsetOf(r) - chParsed.offset) <= OFFSET_TOL_MHZ;
  }

  // 2. Búsqueda por frecuencia (145.750, 438.65, 438,225)
  const fm = FREQ_QUERY_RE.exec(q);
  if (fm) {
    const numStr = fm[1].replace(',', '.');
    const freq = Number(numStr);
    if (Number.isFinite(freq) && freq >= 25 && freq <= 1300) {
      const dec = numStr.includes('.') ? numStr.split('.')[1].length : 0;
      const tol = dec === 0 ? 0.5 : dec === 1 ? 0.06 : dec === 2 ? 0.006 : 0.0006;
      return Math.abs(rxOf(r) - freq) <= tol;
    }
  }

  // 3. Búsqueda de texto tolerante a tildes, guiones, sufijos y combinaciones con canal
  const ch = computeIaruChannel(r);
  const haystack = foldText([
    r.callsign || '',
    r.base_callsign || '',
    r.city || '',
    r.region || '',
    r.locator || '',
    r.notes || '',
    (r.modes || []).join(' '),
    r.dmr_id != null ? String(r.dmr_id) : '',
    r.echolink_node != null ? String(r.echolink_node) : '',
    ch ? `${ch.code} ${ch.legacy || ''}` : '',
    rxOf(r) > 0 ? rxOf(r).toFixed(4) : '',
  ].join(' '));

  const foldedQuery = foldText(q);
  if (!foldedQuery) return true;
  if (haystack.includes(foldedQuery)) return true;

  // Si hay múltiples palabras (p.ej. "R0 Madrid" o "ED1ZBI-B"), cada token debe coincidir
  const tokens = foldedQuery.split(/[\s,/]+/).filter(Boolean);
  if (tokens.length <= 1) return false;
  return tokens.every((tok) => {
    const tokCh = parseChannelQuery(tok);
    if (tokCh) {
      return computeIaruChannel(r) !== null && Math.abs(rxOf(r) - tokCh.rx) <= 0.0005;
    }
    return haystack.includes(tok);
  });
}

/**
 * Extrae el indicativo limpio para consultas externas (RepeaterBook / QRZ.com).
 * Limpia notas tras espacios ('ED3YAN MONTJUIC' -> 'ED3YAN') y sufijos de repetidor/nodo
 * ('EA3GKP-R' -> 'EA3GKP', 'ED1ZBG-C' -> 'ED1ZBG', 'DB0YY-1' -> 'DB0YY', 'GB7IC-B' -> 'GB7IC').
 * Devuelve null si no parece un indicativo válido (p.ej. '50 MHZ').
 */
export function extractLookupCallsign(callsign?: string | null, baseCallsign?: string | null): string | null {
  const candidates = [baseCallsign, callsign].filter((v): v is string => Boolean(v && v.trim()));
  for (const raw of candidates) {
    const firstToken = raw.trim().toUpperCase().split(/\s+/)[0] || '';
    const cleaned = firstToken
      .replace(/[-/]+$/, '')
      .replace(/[-/]([A-Z0-9]{1,3})$/i, (full, _suffix, offset, fullStr) => {
        const prefix = fullStr.slice(0, offset);
        return CALLSIGN_VALID_RE.test(prefix) ? '' : full;
      });
    if (CALLSIGN_VALID_RE.test(cleaned)) {
      return cleaned;
    }
  }
  return null;
}

export function repeaterBookSearchUrl(callsign: string): string {
  return `https://www.repeaterbook.com/row_repeaters/keyword.php?func=result&keyword=${encodeURIComponent(callsign)}&include_simplex=1`;
}

export function qrzLookupUrl(callsign: string): string {
  return `https://www.qrz.com/db/${encodeURIComponent(callsign)}`;
}
