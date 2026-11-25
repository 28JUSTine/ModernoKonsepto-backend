# ModernoKonsepto-WebsitePrototype-backend

Python API for the Moderno Konsepto website. It serves all site content (company info, product categories, products, portfolio projects, store branches) and receives the quotation and dealer-partnership forms.

The website UI lives in the companion repo, [`ModernoKonsepto-WebsitePrototype`](https://github.com/28JUSTine/ModernoKonsepto-WebsitePrototype). Run this backend first, then start the frontend.

**Tech stack:** Python, [FastAPI](https://fastapi.tiangolo.com/), Uvicorn, Pydantic, SQLite with SQLAlchemy and Alembic. Company info, projects, and stores still live in JSON files. Accounts, materials, delivery fees, payment modes, and sales orders live in the database.

## Requirements

- Python 3.11 or newer (`python --version`)

## Run locally

All commands are run from this folder (`ModernoKonsepto-WebsitePrototype-backend`).

### 1. Create a virtual environment (first time only)

```powershell
python -m venv .venv
```

### 2. Install dependencies (first time, and whenever `requirements.txt` changes)

Windows (PowerShell):

```powershell
.\.venv\Scripts\python -m pip install -r requirements.txt
```

macOS / Linux:

```bash
.venv/bin/python -m pip install -r requirements.txt
```

### 3. Start the server

Windows (PowerShell):

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

macOS / Linux:

```bash
.venv/bin/python -m uvicorn app.main:app --reload --port 8000
```

The API is now running at <http://localhost:8000>. Leave this terminal open.

- Health check: <http://localhost:8000/api/health>
- Interactive API docs (try every endpoint in the browser): <http://localhost:8000/docs>

`--reload` restarts the server automatically when you change Python code. On startup the API runs database migrations and, if the database is empty, copies categories and materials out of the JSON files.

The database file is `data/app.db`. It is not committed. Delete that file and restart the API to rebuild and reseed it.

### Admin login

A starter admin is created the first time the database is seeded:

- Email: `admin@modernokonsepto.ph`
- Password: `ModernoAdmin2026`

Set `ADMIN_EMAIL` and `ADMIN_PASSWORD` before starting the server if you want different values. Change this password before the site is public. Buyer accounts are created from the website's Sign up page. Signup cannot create an admin.

> Prefer activating the environment? Run `.\.venv\Scripts\Activate.ps1` (Windows) or `source .venv/bin/activate` (macOS/Linux), then use `uvicorn app.main:app --reload --port 8000`. If PowerShell blocks the activate script, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

## Project structure

```
app/
  main.py              FastAPI app, CORS, router registration
  config.py            Paths, allowed origins, upload limits
  schemas.py           Form validation rules (quotation, partnership)
  storage.py           JSON read/write helpers
  routers/
    catalog.py         Read-only content endpoints
    submissions.py     Form submission endpoints
data/                  Site content: edit these to change what the website shows
  site.json            Company info, contact numbers, hero slides, features, partner section
  categories.json      Product categories
  products.json        Products (specs, colors, features)
  projects.json        Portfolio projects
  stores.json          Store / branch locations
  media/               Images served at /media/<filename>
storage/               Created automatically, git-ignored
  submissions/         quotations.json, partnerships.json
  uploads/             Files attached to quotation requests
```

## API endpoints

| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/health` | Health check |
| GET | `/api/site` | Company info and homepage content |
| GET | `/api/categories` | Product categories with product counts |
| GET | `/api/categories/{slug}` | A single category |
| GET | `/api/products` | Products; optional `?category=`, `?q=` (search), `?featured=true` |
| GET | `/api/products/{slug}` | A single product plus related products. Includes `selling_price`. |
| GET | `/api/page-names` | Pages a logged-in shopper can choose on an order. |
| GET | `/api/delivery-fees` | Municipality delivery fees. Login required. |
| GET | `/api/payment-modes` | Active payment methods. Login required. |
| GET | `/api/delivery-modes` | Delivery choices. Login required. |
| GET, POST | `/api/orders` | The logged-in buyer's orders. The buyer chooses the page when placing an order. |
| GET | `/api/orders/{id}/delivery-receipt.pdf` | That buyer's delivery receipt. |
| GET, POST, PUT | `/api/admin/orders` | Admin sales orders. Includes the page name. Buyers get 403. |
| GET | `/api/admin/orders/{id}/delivery-receipt.pdf` | Delivery receipt PDF. Includes the page name. |
| GET | `/api/admin/orders/{id}/purchase-order.pdf` | Supplier purchase order: materials and quantities only. |
| GET | `/api/admin/buyers` | Buyer accounts for the sales order form. |
| GET | `/api/admin/overview` | Counts and chart numbers for the admin overview. |
| GET, POST, PUT, DELETE | `/api/admin/accounts` | Every account. Admins can add, edit, and delete accounts. |
| GET, POST, PUT, DELETE | `/api/admin/categories` | Product categories. |
| POST, PUT, DELETE | `/api/admin/page-names` | Add, rename, or remove a page name. |
| POST, PUT, DELETE | `/api/admin/delivery-modes` | Add, rename, or remove a delivery mode. |
| GET | `/api/admin/reports/sales` | Sales report. Optional filters: `date_from`, `date_to`, `year`, `month`, `seller`, `page_name`, `payment_mode`. |
| GET | `/api/admin/reports/accounting` | Accounting report. Same filters, plus cost and margin. |
| GET | `/api/admin/reports/{sales or accounting}/excel` | Download that report as Excel. |
| GET | `/api/admin/reports/{sales or accounting}/pdf` | Download that report as PDF. |
| GET | `/api/projects` | Portfolio projects; optional `?sector=` |
| GET | `/api/stores` | Store locations |
| POST | `/api/quotations` | Quotation request (multipart form, optional `attachment` file) |
| POST | `/api/partnerships` | Dealer application (JSON) |
| POST | `/api/auth/signup` | Create a buyer account |
| POST | `/api/auth/login` | Log in and set a session cookie |
| POST | `/api/auth/logout` | End the session |
| GET | `/api/auth/me` | The logged-in user, or 401 |
| GET, POST, PUT, DELETE | `/api/admin/materials` | Admin material list and edits. Includes cost and quantity. Buyers get 403. |
| GET, POST, PUT, DELETE | `/api/admin/delivery-fees` | Admin delivery rates by municipality |
| GET, POST, PUT, DELETE | `/api/admin/payment-modes` | Payment methods, names, and instructions |

## Editing content

- **Materials:** edit them in the website admin at `/admin/materials`. `data/products.json` is only the seed used when the database is first created.
- **Text, stores, projects:** edit the matching file in `data/`. Keep the JSON valid; a missing comma will break that endpoint.
- **Images:** put the file in `data/media/` and set the item's `"image"` field to `"/media/your-file.jpg"`. Items with `"image": null` show a color-swatch placeholder built from their `swatch` or `colors` values.
- **Form submissions:** saved to `storage/submissions/quotations.json` and `storage/submissions/partnerships.json`. Attachments go to `storage/uploads/`.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `ALLOWED_ORIGINS` | `http://localhost:5173` | Comma-separated list of frontend URLs allowed to call the API (CORS). Set this to your real domain in production. |

Example (PowerShell): `$env:ALLOWED_ORIGINS="http://localhost:5173,https://modernokonsepto.ph"` before starting the server.
