# ModernoKonsepto-WebsitePrototype-backend

Python API for the Moderno Konsepto website. It serves all site content (company info, product categories, products, portfolio projects, store branches) and receives the quotation and dealer-partnership forms.

The website UI lives in the companion repo, [`ModernoKonsepto-WebsitePrototype`](https://github.com/28JUSTine/ModernoKonsepto-WebsitePrototype). Run this backend first, then start the frontend.

**Tech stack:** Python, [FastAPI](https://fastapi.tiangolo.com/), Uvicorn, Pydantic. Data is stored in JSON files for now, so no database setup is needed.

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

`--reload` restarts the server automatically when you change Python code. Changes to the JSON files in `data/` show up on the next request, no restart needed.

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
| GET | `/api/products/{slug}` | A single product plus related products |
| GET | `/api/projects` | Portfolio projects; optional `?sector=` |
| GET | `/api/stores` | Store locations |
| POST | `/api/quotations` | Quotation request (multipart form, optional `attachment` file) |
| POST | `/api/partnerships` | Dealer application (JSON) |

## Editing content

- **Text, products, stores, projects:** edit the matching file in `data/`. Keep the JSON valid; a missing comma will break that endpoint.
- **Images:** put the file in `data/media/` and set the item's `"image"` field to `"/media/your-file.jpg"`. Items with `"image": null` show a color-swatch placeholder built from their `swatch` or `colors` values.
- **Form submissions:** saved to `storage/submissions/quotations.json` and `storage/submissions/partnerships.json`. Attachments go to `storage/uploads/`.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `ALLOWED_ORIGINS` | `http://localhost:5173` | Comma-separated list of frontend URLs allowed to call the API (CORS). Set this to your real domain in production. |

Example (PowerShell): `$env:ALLOWED_ORIGINS="http://localhost:5173,https://modernokonsepto.ph"` before starting the server.
