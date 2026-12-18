# Takeoff

Internal multi-purpose Django app: QuickManage TMS API integration first, employee/HR features later. Designed so **test (local)** and **prod (shared cPanel)** stay clearly separated.

## QuickManage docs

- Private Apidog (password-protected): https://quickmanage.apidog.io/
- Short local notes: [docs/quickmanage.md](docs/quickmanage.md)
- **Each company has its own API.** Secrets go in **`.env` only** (not the database).

## Requirements

- Python 3.12+ recommended
- Windows-friendly local workflow (`D:\projects\takeoff-app`)

## Setup (local / test)

```powershell
cd D:\projects\takeoff-app
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
copy .env.example .env
# Edit .env: paste the 6 company client_id/secret pairs (see below).
```

| Variable | Effect |
| --- | --- |
| `DJANGO_ENV=test` (default) | `config.settings.test` |
| `DJANGO_ENV=prod` | `config.settings.prod` |
| `DJANGO_SETTINGS_MODULE` | Defaults to `config.settings` |

### Checks and run

```powershell
$env:DJANGO_ENV = "test"
python manage.py check
python manage.py migrate
python manage.py qm_seed_companies
python manage.py qm_status --list-companies
python manage.py runserver
```

Useful URLs:

- http://127.0.0.1:8000/
- http://127.0.0.1:8000/quickmanage/status/?company=DRIVEGNS (login required)
- http://127.0.0.1:8000/admin/ → **QuickManage companies** (metadata only)

## Multi-company credentials (`.env`)

Slugs are **UPPERCASE**. DB rows hold name/slug/`base_url`/`is_active` only. Paste Create API Credentials into `.env`:

| Company | Slug | Env keys |
| --- | --- | --- |
| DriveGNS | `DRIVEGNS` | `QM_DRIVEGNS_CLIENT_ID` / `QM_DRIVEGNS_CLIENT_SECRET` |
| Triumph | `TRIUMPH` | `QM_TRIUMPH_CLIENT_ID` / `QM_TRIUMPH_CLIENT_SECRET` |
| Ocean7 | `OCEAN7` | `QM_OCEAN7_CLIENT_ID` / `QM_OCEAN7_CLIENT_SECRET` |
| Mode | `MODE` | `QM_MODE_CLIENT_ID` / `QM_MODE_CLIENT_SECRET` |
| Ilim | `ILIM` | `QM_ILIM_CLIENT_ID` / `QM_ILIM_CLIENT_SECRET` |
| Ferrum | `FERRUM` | `QM_FERRUM_CLIENT_ID` / `QM_FERRUM_CLIENT_SECRET` |

Also set once: `QUICKMANAGE_BASE_URL=https://api.quickmanage.com`

After editing `.env`, restart runserver (env is loaded at process start).

```powershell
python manage.py qm_status --list-companies
python manage.py qm_status --company DRIVEGNS --token --search-trips
```

Auth (Apidog): `POST /auth/token` with JSON `client_id`/`client_secret` → Bearer JWT. Details: [docs/quickmanage.md](docs/quickmanage.md).

```python
from quickmanage.client import QuickManageClient

client = QuickManageClient.for_company("DRIVEGNS")
client.ensure_access_token()
client.search_trips({})
```

Never paste real secrets into chat, git, tickets, or the Django admin.

Optional fallback (ignore when using the six `QM_*` pairs): `QUICKMANAGE_CLIENT_ID` / `QUICKMANAGE_CLIENT_SECRET`.

## Test vs prod

| Concern | Test (`DJANGO_ENV=test`) | Prod (`DJANGO_ENV=prod`) |
| --- | --- | --- |
| Settings | `config.settings.test` | `config.settings.prod` |
| DEBUG | On by default | Off unless set |
| SECRET_KEY | Local insecure OK | Must be real |
| ALLOWED_HOSTS | localhost defaults | Required |
| Database | SQLite unless `DATABASE_URL` | Prefer `DATABASE_URL` |
| QuickManage secrets | Local `.env` (`QM_<SLUG>_*`) | Host env / private `.env` (not git) |

## cPanel / shared hosting notes (high level)

1. Python App (Passenger) → `passenger_wsgi.py` or `config/wsgi.py`.
2. Install `requirements.txt`.
3. Set `DJANGO_ENV=prod`, `SECRET_KEY`, and all `QM_<SLUG>_*` on the host (or a non-git `.env`). Prod always allows `ifta.rs.itbranch.rs` and `takeoffapp.itbranch.rs`, with CSRF origins `https://ifta.rs.itbranch.rs` and `https://takeoffapp.itbranch.rs`. SQLite may stay (`DATABASE_URL` empty).
4. `migrate` + `qm_seed_companies` + `collectstatic`. Map `/static/` to `staticfiles/` (Passenger does not serve Django static by itself).

Do not commit `.env` or `db.sqlite3`.

## Apps

| App | Role |
| --- | --- |
| `quickmanage` | Company registry + env-based API client |
| `employees` | Placeholder `Employee` model |

## Left for later

- Broader Takeoff features on top of trips/drivers/etc.
- Expand `employees`
- Git commit / push when Igor asks
