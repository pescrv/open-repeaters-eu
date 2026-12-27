export interface RepeaterItem {
  id: number;
  slug: string;
  callsign: string;
  country_code: string;
  region?: string | null;
  city?: string | null;
  locator: string;
  lat: number;
  lon: number;
  band: string;
  rx: number;
  tx?: number | null;
  offset?: number | null;
  duplex: string;
  tone_mode: string;
  ctcss_tx?: number | null;
  ctcss_rx?: number | null;
  dcs?: string | null;
  modes: string[];
  primary_mode: string;
  dmr_id?: number | null;
  dmr_cc?: number | null;
  echolink_node?: number | null;
  echolink_type?: string | null;
  power_w?: number | null;
  status: string;
  sources: string[];
  primary_source: string;
  last_seen_at?: string | null;
  updated_at?: string | null;
}

export interface BundleMeta {
  scope: string;
  count: number;
  size_bytes: number;
  gzip_bytes: number;
  sha256: string;
  generated_at: string;
  downloaded_at: string;
}

export interface QueuedReport {
  id?: number;
  payload: Record<string, unknown>;
  created_at: string;
}

// Nombre anterior al cambio a CQ Repeaters: renombrarlo borraría los datos offline ya descargados
const DB_NAME = 'open-repeaters-eu-db';
const DB_VERSION = 1;

function openIDB(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains('bundles')) {
        db.createObjectStore('bundles', { keyPath: 'scope' });
      }
      if (!db.objectStoreNames.contains('meta')) {
        db.createObjectStore('meta', { keyPath: 'scope' });
      }
      if (!db.objectStoreNames.contains('report_queue')) {
        db.createObjectStore('report_queue', { keyPath: 'id', autoIncrement: true });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export async function saveBundle(scope: string, meta: BundleMeta, repeaters: RepeaterItem[]): Promise<void> {
  const db = await openIDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(['bundles', 'meta'], 'readwrite');
    tx.objectStore('bundles').put({ scope, repeaters });
    tx.objectStore('meta').put(meta);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

export async function getAllMeta(): Promise<BundleMeta[]> {
  const db = await openIDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('meta', 'readonly');
    const req = tx.objectStore('meta').getAll();
    req.onsuccess = () => resolve(req.result || []);
    req.onerror = () => reject(req.error);
  });
}

export async function getLocalRepeaters(): Promise<RepeaterItem[]> {
  const db = await openIDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('bundles', 'readonly');
    const req = tx.objectStore('bundles').getAll();
    req.onsuccess = () => {
      const all = (req.result || []) as Array<{ scope: string; repeaters: RepeaterItem[] }>;
      const seen = new Set<number>();
      const out: RepeaterItem[] = [];
      for (const b of all) {
        for (const r of b.repeaters || []) {
          if (!seen.has(r.id)) {
            seen.add(r.id);
            out.push(r);
          }
        }
      }
      resolve(out);
    };
    req.onerror = () => reject(req.error);
  });
}

export async function deleteBundle(scope: string): Promise<void> {
  const db = await openIDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(['bundles', 'meta'], 'readwrite');
    tx.objectStore('bundles').delete(scope);
    tx.objectStore('meta').delete(scope);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

export async function enqueueReport(payload: Record<string, unknown>): Promise<void> {
  const db = await openIDB();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('report_queue', 'readwrite');
    tx.objectStore('report_queue').add({
      payload,
      created_at: new Date().toISOString(),
    });
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
}

export async function flushReportQueue(): Promise<number> {
  if (!navigator.onLine) return 0;
  const db = await openIDB();
  const items: QueuedReport[] = await new Promise((resolve, reject) => {
    const tx = db.transaction('report_queue', 'readonly');
    const req = tx.objectStore('report_queue').getAll();
    req.onsuccess = () => resolve(req.result || []);
    req.onerror = () => reject(req.error);
  });
  let sent = 0;
  for (const item of items) {
    try {
      const resp = await fetch('/api/v1/reports', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(item.payload),
      });
      if (resp.ok || resp.status === 404 || resp.status === 422) {
        await new Promise<void>((resolve, reject) => {
          const tx = db.transaction('report_queue', 'readwrite');
          tx.objectStore('report_queue').delete(item.id!);
          tx.oncomplete = () => resolve();
          tx.onerror = () => reject(tx.error);
        });
        if (resp.ok) sent++;
      }
    } catch {
      break;
    }
  }
  return sent;
}
