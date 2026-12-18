# QuickManage integration (Takeoff)

**Private docs:** https://quickmanage.apidog.io/ (unlock with `QUICKMANAGE_APIDOG_PASSWORD` in local `.env`)  
**API host (prod):** https://api.quickmanage.com  
**App login:** https://app.quickmanage.com/  
**Takeoff path:** `D:\projects\takeoff-app`  
**Last verified:** 2026-12-17 (Europe/Belgrade)

> Never commit `.env`, never paste `client_id` / `client_secret` / tokens / Apidog password into chat or git.

---

## 1. Auth

| Item | Value |
| --- | --- |
| Token URL | `POST https://api.quickmanage.com/auth/token` |
| Content-Type | `application/json` |
| Body | `{ "client_id": "<id>", "client_secret": "<secret>" }` |
| Grant style | Custom JSON client credentials (not OAuth2 form-urlencoded) |
| Scopes | None documented |
| Success | `data.access_token` (JWT), `data.expire` (timestamp string) |
| API calls | Header `Authorization: Bearer <access_token>` |
| Cred source | QuickManage TMS → **Create API Credentials** (per company) |
| Length checks (401 examples in Apidog) | `client_id` 12 chars; `client_secret` 32 chars |

Takeoff calls `/auth/token` **without** a prior Bearer header (body credentials only). Apidog’s OpenAPI marks Bearer on that route; that is treated as a docs quirk.

Optional env overrides:

- `QUICKMANAGE_BASE_URL` (default `https://api.quickmanage.com`)
- `QUICKMANAGE_TOKEN_PATH` (default `/auth/token`)
- `QUICKMANAGE_TOKEN_URL` (full URL override)

---

## 2. Multi-company setup

Each QuickManage company has its own API credentials.

| Layer | What it stores |
| --- | --- |
| DB `QuickManageCompany` | Metadata only: `name`, UPPERCASE `slug`, optional `base_url`, `is_active` |
| `.env` | Secrets: `QM_<SLUG>_CLIENT_ID` / `QM_<SLUG>_CLIENT_SECRET` |

### Companies (canonical UPPERCASE slugs)

| Name | Slug | Env keys |
| --- | --- | --- |
| DriveGNS | `DRIVEGNS` | `QM_DRIVEGNS_CLIENT_ID` / `QM_DRIVEGNS_CLIENT_SECRET` |
| Triumph | `TRIUMPH` | `QM_TRIUMPH_CLIENT_ID` / `QM_TRIUMPH_CLIENT_SECRET` |
| Ocean7 | `OCEAN7` | `QM_OCEAN7_CLIENT_ID` / `QM_OCEAN7_CLIENT_SECRET` |
| Mode | `MODE` | `QM_MODE_CLIENT_ID` / `QM_MODE_CLIENT_SECRET` |
| Ilim | `ILIM` | `QM_ILIM_CLIENT_ID` / `QM_ILIM_CLIENT_SECRET` |
| Ferrum | `FERRUM` | `QM_FERRUM_CLIENT_ID` / `QM_FERRUM_CLIENT_SECRET` |

Also useful:

- `QUICKMANAGE_APIDOG_PASSWORD` — docs site unlock only
- Optional single-company fallback: `QUICKMANAGE_CLIENT_ID` / `QUICKMANAGE_CLIENT_SECRET` (prefer the six `QM_*` pairs)

Seed metadata rows:

```powershell
python manage.py qm_seed_companies
```

---

## 3. Endpoints verified in Takeoff

| Step | Request | Notes |
| --- | --- | --- |
| Health | `GET /` | Public welcome; no auth |
| Token | `POST /auth/token` | Per-company `.env` credentials |
| Smoke read | `POST /x/trips/search` with body `{}` | Bearer JWT; returns paginated trips |

### Per-company verification (2026-12-17, Europe/Belgrade)

| Company | Token | `POST /x/trips/search` | `data.count` | Error |
| --- | --- | --- | --- | --- |
| DRIVEGNS | ok | ok | 2375 | — |
| TRIUMPH | ok | ok | 1876 | — |
| OCEAN7 | ok | ok | 0 | — (empty tenant data; auth still ok) |
| MODE | ok | ok | 50 | — |
| ILIM | ok | ok | 3973 | — |
| FERRUM | ok | ok | 1 | — |

All six: credentials present, token issued, authenticated search succeeded.

---

## 4. Response shapes (no PII / no secrets)

### Token success (shape only)

```json
{
  "error-fields": null,
  "message": "",
  "data": {
    "access_token": "<JWT — do not log>",
    "expire": "<timestamp>"
  }
}
```

### Trips search success (observed)

Top-level / `data` keys:

- `message` — e.g. `"OK"`
- `data.count` — total matching trips
- `data.page`, `data.page_size` — pagination
- `data.items` — array of trip objects

Observed **item field names** (values omitted; may include business PII when present):

`id`, `trip_num`, `ref_number`, `po_number`, `other_number`, `status`, `shipment_type`, `one_way`, `schedule_date`, `delivery_date`, `created_at`, `customer_id`, `customer_name`, `booked_by`, `remit_payment_to_name`, `hauling_rate`, `service_fee`, `assignees_rate`, `accessorials`, `accessorials_total`, `accessorials_service_fee`, `stops`, `files`

Nested `stops` / `files` / rate objects exist; treat contents as sensitive.

---

## 5. How to run checks

```powershell
cd D:\projects\takeoff-app
.\.venv\Scripts\Activate.ps1
$env:DJANGO_ENV = "test"

python manage.py qm_seed_companies
python manage.py qm_status --list-companies

# One company (masks token):
python manage.py qm_status --company DRIVEGNS --token --search-trips

# Repeat for: TRIUMPH OCEAN7 MODE ILIM FERRUM
```

Python:

```python
from quickmanage.client import QuickManageClient

client = QuickManageClient.for_company("DRIVEGNS")
client.ensure_access_token()
result = client.search_trips({})  # do not print raw items in logs/chat
```

HTTP status helper: `/quickmanage/status/?company=DRIVEGNS` (does not return secrets).

---

## 6. Available data (what Takeoff can pull)

Full Apidog index (after unlock): https://quickmanage.apidog.io/llms.txt

### Endpoint groups / resources

- **Authentication** — `POST /auth/token` (JWT for everything below).
- **Trips** (primary for dispatcher stats) — search (`POST /x/trips/search`), import, staging CRUD, update stops/status/files, trip notes.
- **Drivers** — staging import + search + get + partial update (includes assigned truck).
- **Customers** — staging import + search + get + partial update (incl. representatives).
- **Trucks** — staging import + search + get + partial update (assigned drivers, linked trailer).
- **Trailers** — staging import + search + get + partial update (linked truck).
- **Files** — upload (base64 BOL/Other) + download trip files.
- **Users** — search by id / name / status / **role** (`UserInfo`: id, first_name, last_name, role).
- **Webhooks** — subscribe to `load.created`, `load.updated` (plus list/get/delete/renew/test).
- **Reports** (read-only metadata + table content already generated in QM) — types include: `trip`, `fuel`, `toll`, `statement`, `receivable`, `1099`, `adjustment`, `maintenance`, `inspection`, `driver-perf`, and several `account-resource-*` variants.
- **Maintenance orders** — staging import → promote to work orders.

### Dispatcher-stat fields (from Trips Search)

| Need | API field(s) | Notes |
| --- | --- | --- |
| Gross (QM UI) | After Magic + Magic | = assignees + delivered accessorials + service_fee on trucked trips |
| After Magic | `assignees_rate` + delivered `accessorials_total` | Accessorials only when `status=delivered` |
| Magic | `service_fee` (trucked trips) | Exclude truckless trips’ service_fee |
| Paid to assignees | `assignees_rate` | Trucks / outsourced carriers (excl. accessorials in API field) |
| Miles | `stops[].distance`, `stops[].deadhead` | Sum per trip; **no top-level miles field** |
| RPM | *(not a field)* | Derive e.g. `hauling_rate / sum(stops[].distance)` (confirm business rule) |
| Dispatcher name/id | `booked_by.id`, `booked_by.first_name`, `booked_by.last_name` | Filter search with `booked_by_id`; no field literally named `dispatcher` |
| Stop-level rate/miles | `stops[].rate`, `distance`, `deadhead` | Useful for segment RPM |
| Status / dates | `status`, `schedule_date`, `delivery_date`, `created_at` | Filterable in search |
| Customer | `customer_id`, `customer_name` | |

Also on stops (ops context, not pure $ stats): assigned truck/trailer/drivers, appointment times, check-in/out, address, equipment, weight, commodity.

---

## 7. Broader API catalog (Apidog)

After password unlock, index: https://quickmanage.apidog.io/llms.txt

| Area | Examples |
| --- | --- |
| Auth | `POST /auth/token` |
| Trips | search, import, staging, status/stops/files/notes |
| Drivers | staging + `POST /x/drivers/search` + GET/PATCH |
| Customers | staging + search + GET/PATCH |
| Trucks / Trailers | staging + search + GET/PATCH |
| Files | upload / download |
| Users | `POST /x/users/search` |
| Webhooks | register / list / get / delete / renew / test |
| Reports | list + content |
| Maintenance orders | staging import flow |

---

## 8. HTML viewer + dispatcher analytics

Login required (`/accounts/login/`). Local admin user: `admin`.

| URL | Purpose |
| --- | --- |
| http://127.0.0.1:8000/trips/ | Imported trips table |
| http://127.0.0.1:8000/analytics/dispatchers/ | **Unified** dispatcher gross / miles / RPM (all companies) |
| http://127.0.0.1:8000/analytics/dispatchers/?company=DRIVEGNS | Same view filtered to one company |
| http://127.0.0.1:8000/browse/users/ | QM users |
| http://127.0.0.1:8000/browse/drivers/ | Drivers |
| http://127.0.0.1:8000/browse/customers/ | Customers |
| http://127.0.0.1:8000/browse/trucks/ | Trucks |
| http://127.0.0.1:8000/browse/trailers/ | Trailers |

CLI analytics (default = all companies):

```powershell
python manage.py qm_dispatcher_stats
python manage.py qm_dispatcher_stats --breakdown
python manage.py qm_dispatcher_stats --company DRIVEGNS
```

Match QM UI: **After Magic** = Σ `assignees_rate` + Σ `accessorials_total` on `delivered` trips; **Magic** = Σ `service_fee` on trips with an assigned truck; **Gross** = After Magic + Magic. Total miles = Loaded + Empty; RPM = Gross / Total miles. TV: **GPU** = Gross / distinct drivers; **DRPM** = After Magic / Total miles. Rows limited to `QMUser.role` in `DISPATCH` / `DISPATCH WITH FILE` (excludes HELPLINE, ACCOUNTANT, etc.).

### Dispatcher identity match rule

Same person across tenants is merged for the unified view:

1. **Prefer QM user id** — `Trip.booked_by_id` / `QMUser.qm_id`. The same UUID in multiple companies counts as one dispatcher.
2. **Else name + email** — if distinct user ids share the same normalized `first_name` + `last_name` + `email`, they are unioned.
3. Trips with empty `booked_by` are omitted.

The HTML page prints this rule; optional per-company breakdown rows appear under a dispatcher when they booked in more than one company (`?breakdown=0` hides them).

UI filters (GET): `company`, `q` (name/email contains), `sort` = `gross|assignees|magic|rpm|miles|loaded|empty|trips|name`, `dir` = `asc|desc` (default gross desc), `period` = `all|this_week|this_month|last_month|this_year|custom` with optional `from`/`to` (`YYYY-MM-DD`). Period filters trips by the first pickup stop appointment local date (week = Mon–Sun; period bounds use Europe/Belgrade). **After Magic** / **Magic** / **Gross** match QM UI (see above). **Loaded** = Σ `stops[].distance`, **Empty** = Σ `stops[].deadhead`, **Total miles** = Loaded + Empty. RPM = Gross / Total miles. Column headers toggle sort. Rows stay grouped by merged dispatcher identity.

`/quickmanage/status/` is a JSON probe and requires a logged-in superuser.

### TV wall

http://127.0.0.1:8000/analytics/dispatchers/tv/ — horizontal dispatcher cards (trips, gross, After Magic, magic, miles, RPM). Defaults: `period=this_week`, sort gross desc; toggles for this month / RPM. Auto-refresh every 5 minutes (`?refresh=300`). **Auth:** `login_required` (default). For a true kiosk without a Django session, a shared token/query gate can be added later if you want that.

### Sync button (login required)

- Header **Sync** and `/quickmanage/sync/` — CSRF POST runs upsert for all companies (entities + trips).
- Trips: **incremental** when `SyncState.last_successful_sync_at` exists — two passes: (1) `updated_at` after ~7 days (catches late-booked trips with older `schedule_date` + status/rate updates), (2) `schedule_date` in a ~21-day lookback (this_week/month safety). Else full window from `2025-01-01`.
- Flash message shows fetched / created / updated counts. No secrets in the UI.

---

## 9. Trip + entity import


Models:

- `Trip` — unique `(company, qm_trip_id)`; stores hauling/accessorials rates, booked_by id/name, summed stop `distance`/`deadhead`, status, dates; optional `raw` JSON for first-pass validation.
- `SyncState` — per company `last_successful_sync_at`, last filter note, counts/errors.

Command (CLI only; no public web import URL):

```powershell
# Bounded first sync (recommended): schedule_date after a date, paginated
python manage.py qm_import_trips --company DRIVEGNS --schedule-after 2025-01-01 --page-size 100 --max-pages 20

# All six companies with the same filter
python manage.py qm_import_trips --all --schedule-after 2025-01-01 --max-pages 20
```

How the first verification import works:

- Uses Apidog `POST /x/trips/search` with `query=""`, optional `filters` on `schedule_date` (`date_is_after` / `date_is_before`), `page` (0-based), `page_size`.
- Upserts by `(company, qm_trip_id)`.
- `--max-pages` caps volume (default 20). `--max-pages 0` means unlimited — use carefully.
- Prints counts + masked sample field sanity (no secrets / full UUIDs truncated).

Without `--schedule-after`, the importer still paginates but may pull a large history; prefer a date bound for verification.

### Entity import (users / drivers / customers / trucks / trailers)

```powershell
python manage.py qm_import_entities --all-types --all-companies --max-pages 20
# or one type/company:
python manage.py qm_import_entities --type users --company DRIVEGNS --max-pages 20 --link-trips
```

Uses `POST /x/<entity>/search` with empty filters, same pagination pattern as trips. After users import, trips are linked via `Trip.booked_by_id` → `QMUser` (`booked_by_user` FK).

---

## 10. Code map

| Path | Role |
| --- | --- |
| `quickmanage/models.py` | Company, Trip, QMUser, Driver, Customer, Truck, Trailer, sync state |
| `quickmanage/import_trips.py` / `import_entities.py` / `search_import.py` | Upsert importers |
| `quickmanage/browse_views.py` | HTML browse + dispatcher analytics |
| `quickmanage/management/commands/qm_import_trips.py` | Trip import |
| `quickmanage/management/commands/qm_import_entities.py` | Entity import |
| `quickmanage/management/commands/qm_dispatcher_stats.py` | CLI dispatcher stats |
| `.env.example` | Empty placeholders for all keys |
