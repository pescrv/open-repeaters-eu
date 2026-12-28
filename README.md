# CQ Repeaters

Directorio abierto de repetidores de radioaficionado (Europa). Producto hermano de CQ, con repositorio y despliegue propios. Antes se llamaba *Open Repeaters EU*; el repositorio, los contenedores, los dominios y la base IndexedDB del navegador conservan el nombre anterior.

> **Sin licencia:** este repositorio todavía no tiene archivo `LICENSE`, así que el código no puede reutilizarse legalmente por terceros.

Plataforma web abierta (**PWA offline-first + páginas SEO**) y **self-hosted** con Docker Compose para localizar repetidores de radioaficionado (**FM, DMR, D-STAR, C4FM y EchoLink**) mediante GPS en **España (`ES`)**, **Portugal (`PT`)**, **Francia (`FR`)** y el resto de **Europa**.

Sin suscripciones, sin bases de datos en la nube y sin scraping de fuentes privadas.

---

## Arquitectura

| Servicio | Stack | Función |
| --- | --- | --- |
| `pipeline` | Python 3.12 + SQLite WAL | ETL modular (`BaseConnector`), caché local, guarda de umbral mínimo (`ETL_MIN_RATIO`), deduplicación, reaplicación de `overrides`, generación de bundles `.json.gz` + `manifest.json` con SHA-256 y planificador diario (`ETL_CRON`). |
| `api` | FastAPI + Python 3.12 + SQLite WAL | API REST con `ETag`/`304`, `gzip`, búsqueda FTS5, consultas de proximidad (Haversine + acimut), exportación **CHIRP CSV** (17 columnas exactas), cola de reportes comunitarios y endpoints admin protegidos por Bearer token (*fail-closed*). |
| `web` | Astro + Tailwind + `vite-plugin-pwa` (Workbox) + Nginx | Frontend móvil de alto contraste (claro/oscuro), GPS "Cerca de mí", brújula de rumbo, gestor de paquetes offline en **IndexedDB** (`ES`, `PT`, `FR`, `EU`), cola de reportes offline, páginas `/es/`, `/pt/`, `/fr/`, `/sources/` y proxy inverso hacia `/api/`. |
| `backup` | Perfil Docker + `sqlite3 .backup` | Snapshot consistente en caliente de SQLite (seguro en modo WAL), verificación `PRAGMA integrity_check`, compresión gzip y rotación automática. |

---

## Fuentes de datos verificadas (Fase 0 — 2026-12-24)

| Conector | URL | Estado | Notas |
| --- | --- | --- | --- |
| **HearHam** | `https://hearham.com/api/repeaters/v1` | Activo | HTTP 200 sin auth, JSON (~10.3 MB, ~24.962 registros globales). Frecuencias en Hz; modos normalizados. |
| **BrandMeister** | `https://api.brandmeister.network/v2/device` | Activo | HTTP 200 sin auth, JSON (~9.9 MB, ~33.554 dispositivos DMR). ES (`214`): ~1.456, PT (`268`): ~342, FR (`208`): ~536. |
| **EchoLink KMZ** | `https://www.echolink.org/node_location.kmz` | Activo | HTTP 200 sin auth, KMZ/KML (~101 KB). Filtrado estricto a nodos RF `-R` y `-L`. |
| **ANFR Open Data (FR)** | `https://data.anfr.fr/` | Deshabilitado (stub) | La API clásica Explore v2.1 devolvió HTTP 404 en la inspección. |
| **ÖVSV (AT)** | `https://repeater.oevsv.at/en/list` | Deshabilitado (stub) | SPA Angular sin API REST/CSV pública documentada. |

### Listados españoles (importación puntual del 2026-12-28)

Los repetidores que solo salen en listados antiguos o secundarios, sin ninguna fuente que los declare activos, quedan **por confirmar** (`status='unverified'`, `is_active=0`): están en la base pero no en la app.

Los **hotspots personales** (solo en BrandMeister y con ID de 7 o más cifras, símplex o 2 W o menos) tampoco se publican.

Solo se publican repetidores: quedan fuera todos los registros en **símplex** y los enlaces **EchoLink `-L`**, de cualquier fuente y país.

La app está pensada para walkies FM de doble banda: solo publica repetidores con **FM en 2 m o 70 cm**. Los solo digitales (DMR, D-STAR, C4FM) y los de otras bandas quedan en la base, ocultos.

`pipeline/connectors/listings.py` lee `data/imports/<fuente>.csv` (URE, RadioID, EA5YC, EA1KN, EA4T, EA5PG, EA4FFI, EA7EER, el PDF de URE de 2019, EA4GAX, EA1AOC, URE Baleares, URE San Vicente y EA3FHP; este último es CC BY 4.0). Ninguno publica una licencia de reutilización; si un titular pide la retirada, borra su CSV, ejecuta `DELETE FROM source_records WHERE source_name = '<fuente>'` y relanza el ETL.

> **Propiedad intelectual:** Prohibido ingestar RepeaterBook o URCAT (radioaficionats.cat) sin permiso escrito: sus condiciones lo exigen. Tampoco EA3RCQ, REP ni listados privados. Las correcciones comunitarias viven en la tabla `overrides` (licencia `CC-BY-4.0`) y **nunca** son sobrescritas por el ETL.

---

## Exportación CHIRP

`GET /api/v1/export/chirp.csv` (`lat`+`lon`+`radius_km`, o `country`).

- Solo FM por defecto (`include_digital=true` para el resto); se omiten los marcados como inactivos.
- El subtono se exporta como `Tone` (solo transmisión), nunca `TSQL`. DCS como `Cross` / `DTCS->`.
- Los nodos EchoLink simplex (sin desplazamiento, sin verificar) se excluyen salvo `include_echolink=true`.
- `power_w` es la potencia del equipo del usuario (5 W por defecto), no la del repetidor.
- `TStep` se elige según la frecuencia (12.5, 5 o 6.25 kHz).

**Cobertura incompleta:** el CSV solo contiene lo que publican las fuentes abiertas. HearHam trae muchos repetidores sin subtono (se marcan como `tono desconocido`) y le faltan muchos de 70 cm. Los listados de EA4T/URE no se ingieren: no declaran licencia de reutilización.

---

## Puesta en marcha rápida

```bash
cp .env.example .env
# Opcional: genera un token admin >= 32 caracteres para aprobar reportes
# openssl rand -hex 32
nano .env

docker compose up -d --build
```

Comprueba el estado:

```bash
curl -s http://127.0.0.1:8080/health | jq
curl -s http://127.0.0.1:8080/api/v1/status | jq
```

Abre en el navegador:
- App GPS / PWA: `http://localhost:8080/`
- Gestor offline (`ES`, `PT`, `FR`, `EU`): `http://localhost:8080/offline/`
- Fuentes y atribución legal: `http://localhost:8080/sources/`

---

## Ejecutar manualmente un conector ETL

```bash
# Todos los conectores
docker compose exec pipeline python -m pipeline.run_etl

# Solo un conector concreto
docker compose exec pipeline python -m pipeline.run_etl --source hearham
docker compose exec pipeline python -m pipeline.run_etl --source brandmeister
docker compose exec pipeline python -m pipeline.run_etl --source echolink
```

---

## Servir públicamente con HTTPS (iOS Safari / PWA)

En **iOS Safari**, tanto la **API de Geolocalización (`navigator.geolocation`)** como el **Service Worker** requieren un contexto seguro (**HTTPS** o `localhost`).

Usa el archivo [`Caddyfile.example`](./Caddyfile.example) (o Nginx / Cloudflare Tunnel) apuntando a `127.0.0.1:8080`. Solo el puerto `${HTTP_PORT:-8080}` del servicio `web` se expone en el host (por defecto ligado a `127.0.0.1`).

---

## Backups rotativos de SQLite (modo WAL)

Nunca copies `repeaters.db` en crudo mientras está en modo WAL. Usa el perfil `backup` incluido o el script [`scripts/backup_db.sh`](./scripts/backup_db.sh):

```bash
docker compose --profile backup run --rm backup
```

Para programarlo a diario vía cron del host (05:15 UTC):

```cron
15 5 * * * cd /ruta/a/open-repeaters-eu && docker compose --profile backup run --rm backup >> /var/log/open-repeaters-backup.log 2>&1
```

---

## Tests

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e "./pipeline[dev]" -e "./api[dev]"
pytest -v
```
