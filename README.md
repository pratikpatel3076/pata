# PATA

PATA is an evidence-based AI Indian address resolver. It accepts messy Indian addresses, extracts structured fields, validates pincodes against an India Post directory, searches OpenStreetMap landmarks when available, scores multiple location candidates, and reports confidence with reasons and warnings.

PATA is designed to avoid silently guessing. Low-confidence results are marked for manual verification.

## Quick Start

PATA runs as two local processes: a FastAPI backend on port `8000` and a Vite frontend on port `5173`.

### Start the backend

From PowerShell at the repository root:

```powershell
.\.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
python -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

### Start the frontend

Open a second PowerShell terminal:

```powershell
cd frontend
npm install
npm run dev -- --host 127.0.0.1
```

Open http://127.0.0.1:5173/ in a browser. The frontend proxies `/api` requests to the backend.

Confirm the backend is ready with:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

The expected response reports `status: ok` and a loaded pincode dataset.

## Features

- Parses structured, messy, Hinglish, transliterated, and regional-script addresses.
- Detects house, street, locality, city, state, pincode, landmark, and spatial relation fields.
- Validates and corrects pincodes using the bundled India Post CSV dataset.
- Uses OpenStreetMap Nominatim for coarse geocoding when a pincode anchor is unavailable.
- Uses the Overpass API to find nearby landmarks and verify landmark claims.
- Scores candidates using weighted evidence:
  - pincode
  - locality
  - city and state
  - landmark name
  - relation distance
  - street text
- Runs self-checks before returning a result.
- Downgrades confidence when evidence is missing, conflicting, or unavailable.
- Displays the result, evidence, candidate comparison, reasoning, warnings, and map in the frontend.
- Stores only a privacy-preserving audit record; raw addresses are not persisted.
- Supports persistent light and dark themes.

## Architecture

```mermaid
flowchart LR
    U[User enters address] --> F[React frontend]
    F -->|POST /api/resolve| B[FastAPI backend]
    B --> P[Parser agent]
    P --> D[Pincode agent]
    D --> C{Pincode context available?}
    C -->|No| N[Nominatim geocoder]
    C -->|Yes| O[Overpass landmark search]
    N --> O
    O --> G[Candidate generation]
    G --> S[Weighted scoring]
    S --> Q[Self-check and confidence gate]
    Q --> R[ResolveResponse]
    R --> F
    F --> M[Leaflet map and evidence panels]
```

## Project Structure

```text
backend/
  app/
    agents/
      candidate.py       Candidate generation and geocoder fallback
      landmark.py        OpenStreetMap landmark search
      parser.py          Address parsing and normalization
      pincode.py         Pincode verification and correction
      self_check.py      Confidence checks and gating
    api/routes.py        HTTP API endpoints
    models/schemas.py    Pydantic request and response models
    services/
      pipeline.py        End-to-end resolution workflow
      pincode_data.py    CSV dataset loading and searching
      scoring.py         Weighted candidate scoring
      geocoder.py        Nominatim client
      overpass.py        Overpass API client and cache
      llm.py             Optional LLM adapter
      audit.py           Privacy-aware audit records
    config.py             Environment-backed settings
    main.py               FastAPI application and lifecycle
  data/pincodes.csv       Bundled pincode directory
  tests/                  Backend test suite
  requirements.txt        Runtime dependencies
  requirements-dev.txt    Test/development dependencies

frontend/
  src/
    App.jsx               Main UI and theme state
    api.js                Backend API client
    components/           Address form, map, results, and evidence cards
    data/demoAddresses.js Example addresses
    types.js              Shared geographic helper functions
    index.css             Global theme and layout styles
  package.json             Frontend scripts and dependencies
  vite.config.js           Vite server and API proxy configuration
```

## Requirements

- Python 3.10 or newer
- Node.js 18 or newer
- npm
- Internet access for Nominatim, Overpass, and OpenStreetMap map tiles

The backend can run without an LLM. The default configuration uses deterministic parsing and scoring when no LLM endpoint is configured.

## Installation

### 1. Backend environment

From PowerShell at the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
```

If PowerShell blocks activation for the current session:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
```

### 2. Frontend dependencies

```powershell
cd frontend
npm install
```

## Running the Application

Run the backend and frontend in separate terminals.

### Backend

From the repository root, use `--app-dir` so Python can resolve the `app` package reliably:

```powershell
.\.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

Backend URLs:

- API: http://127.0.0.1:8000
- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- Health: http://127.0.0.1:8000/api/health

### Frontend

In a second terminal, from the repository root:

```powershell
cd frontend
npm run dev -- --host 127.0.0.1
```

Open:

- http://127.0.0.1:5173/

The Vite development server proxies all `/api` requests to `http://localhost:8000`.

## How Resolution Works

For every submitted address, the backend performs these stages:

1. **Parsing**
   - Normalizes Unicode digits and common abbreviations.
   - Detects script and language labels.
   - Extracts address components and landmark relations such as `near` and `opposite`.
   - Produces a normalized address and auditable corrections.

2. **Pincode verification**
   - Loads `backend/data/pincodes.csv` at application startup.
   - Looks up exact pincodes first.
   - Searches locality and post-office names when needed.
   - Flags invalid pincodes and can suggest a directory-supported replacement.

3. **Geographic context**
   - Uses the median coordinate of matching pincode records as an area context.
   - Falls back to Nominatim only when no pincode coordinate is available.
   - A geocoder result is treated as coarse context, not as a house-level answer.

4. **Landmark evidence**
   - If the address claims a landmark and context is available, queries Overpass near that context.
   - Matches landmark names and categories.
   - Uses a local disk/memory cache and retries configured Overpass endpoints.
   - External service failures produce degraded results and warnings rather than crashing the workflow.

5. **Candidate generation and scoring**
   - Builds candidate coordinates from the pincode directory, landmarks, and geocoder results.
   - Scores candidates with the configured evidence weights.
   - Excludes evidence components that do not apply to a particular address.

6. **Self-check and confidence gate**
   - Checks pincode compatibility, locality compatibility, landmark existence, distance, conflicts, evidence sufficiency, dataset availability, and privacy handling.
   - Applies confidence penalties for weak or conflicting evidence.
   - Labels results `HIGH`, `MEDIUM`, or `LOW`.
   - Low-confidence results require manual verification and may have no selected coordinate.

7. **Response and audit**
   - Returns structured JSON to the frontend.
   - Records request ID, corrections, evidence IDs, confidence, timing, and a hash prefix.
   - Does not store the original raw address.

### Frontend behavior

The frontend is a React JavaScript application built with Vite. Its normal workflow is:

1. On startup, it calls `GET /api/health` and displays the API and dataset status.
2. The user enters an address or selects one of the built-in scenarios.
3. Clicking **Resolve Address**, or pressing `Ctrl+Enter` inside the input, sends the address to `POST /api/resolve`.
4. A progress row shows the active pipeline stages while the request is running.
5. The result view displays the confidence level, coordinates, Leaflet map, normalized address, parsed fields, pincode evidence, landmarks, candidate scores, reasoning, self-checks, warnings, timing, and estimated cost.
6. The light/dark theme button changes the visual theme and saves the preference in browser storage.

The map is visible before a request is made and is centered on India. After a successful request it automatically fits the returned coordinates, pincode area, landmarks, and alternate candidates. Map tiles and live landmark evidence depend on external OpenStreetMap services.

### Result states

- **HIGH**: evidence passed the configured high-confidence threshold.
- **MEDIUM**: a usable result exists, but evidence is weaker than the high-confidence threshold.
- **LOW**: evidence is ambiguous, incomplete, conflicting, or externally unavailable. The result is marked for manual verification and may not include selected coordinates.
- **Degraded mode**: an external service such as Overpass or Nominatim was unavailable. The backend still returns the strongest result supported by local evidence and includes warnings.

## API Reference

All application routes use the `/api` prefix.

### `GET /api/health`

Returns service readiness and dataset status.

Example:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

Important fields include `status`, `dataset_loaded`, `dataset_records`, `overpass_endpoints`, and `llm_configured`.

### `GET /api/config`

Returns public runtime configuration such as scoring weights, confidence thresholds, enabled external services, and dataset statistics.

### `POST /api/resolve`

Resolves an address.

Request:

```json
{
  "address": "Opposite Ganesh Temple, near Ramesh Colony, Madhurawada, Visakhapatnam 530048"
}
```

The response includes:

- normalized address
- parsed fields
- corrected fields
- pincode evidence
- landmark evidence
- candidate scores
- selected coordinates
- confidence level
- self-check report
- warnings and reasons
- timing and estimated cost
- request ID for audit lookup

### `GET /api/evidence/{request_id}`

Returns the privacy-aware audit record for a recent request. Audit records are held in memory and expire when the process restarts or the configured store limit is exceeded.

## Configuration

Settings use the `PATA_` environment-variable prefix and can also be placed in `backend/.env`.

Common settings:

| Variable | Default | Purpose |
| --- | --- | --- |
| `PATA_ENVIRONMENT` | `development` | Runtime environment label |
| `PATA_LOG_LEVEL` | `INFO` | Backend log level |
| `PATA_PINCODE_CSV_PATH` | bundled CSV path | Pincode dataset location |
| `PATA_OSM_ENABLED` | `true` | Enables Overpass landmark searches |
| `PATA_GEOCODER_ENABLED` | `true` | Enables Nominatim fallback |
| `PATA_OVERPASS_TIMEOUT_S` | `8.0` | Overpass request timeout |
| `PATA_OVERPASS_RADIUS_M` | `1500` | Landmark search radius |
| `PATA_CACHE_TTL_S` | `1800` | OSM cache lifetime |
| `PATA_CACHE_DISK_PATH` | backend data cache | OSM cache file |
| `PATA_CONTACT_EMAIL` | demo address | Nominatim contact identifier |
| `PATA_LLM_BASE_URL` | unset | Optional OpenAI-compatible endpoint |
| `PATA_LLM_API_KEY` | unset | Optional LLM key |
| `PATA_LLM_MODEL` | `gpt-4o-mini` | Optional model name |
| `PATA_CONFIDENCE_HIGH` | `80` | HIGH threshold |
| `PATA_CONFIDENCE_MEDIUM` | `60` | MEDIUM threshold |

Do not commit real API keys. Use environment variables or an ignored `.env` file.

## Optional LLM Configuration

PATA works without an LLM. To enable optional parsing assistance for difficult addresses, configure an OpenAI-compatible service before starting the backend:

```powershell
$env:PATA_LLM_BASE_URL = "https://your-provider.example/v1/chat/completions"
$env:PATA_LLM_API_KEY = "your-key"
$env:PATA_LLM_MODEL = "your-model"
```

The LLM is used only when deterministic parsing considers an address difficult enough to need assistance. The final candidate scoring and confidence gate remain deterministic.

## Testing

Install development dependencies:

```powershell

.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
```

Run all backend tests:

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -q
```

Run focused tests:

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests\test_parser.py -q
.\.venv\Scripts\python.exe -m pytest backend\tests\test_scoring.py -q
.\.venv\Scripts\python.exe -m pytest backend\tests\test_api.py -q
```

Build the frontend:

```powershell
cd frontend
npm run build
```

The backend test suite covers parsing, pincode matching, scoring, self-check behavior, API responses, text utilities, and external-service fallbacks.

Preview the production frontend:

```powershell
cd frontend
npm run preview
```

## Troubleshooting

### `ModuleNotFoundError: No module named 'app'`

Start Uvicorn with the backend import directory:

```powershell
.\.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

### Frontend says `backend unreachable`

Confirm the backend is running and check:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

Also make sure the frontend is opened at port `5173`, because the Vite proxy is configured for that development origin.

### Map controls appear but map tiles are blank

Leaflet can render its map and controls without tile images. OpenStreetMap tiles require outbound network access. Check browser network access and proxy/firewall rules. Overpass and Nominatim availability can also vary independently from the frontend.

### Windows blocks a compiled dependency DLL

Some Windows Application Control policies block native Python or Node modules. The current backend avoids pandas at runtime by loading the CSV with Python's standard library. If another native package is blocked, use an approved Python environment, WSL, or a container according to your machine's security policy.

## Privacy and Limitations

- The application processes raw addresses transiently during a request.
- The audit store keeps a hash prefix and derived evidence, not the raw address.
- Pincode coordinates represent an area or post-office context, not necessarily a building entrance.
- Nominatim and Overpass are public services with rate limits and availability constraints.
- A `HIGH` or `MEDIUM` result is evidence-based, not a guarantee of a precise postal address.
- A `LOW` result should be manually verified before use.

## License and Data Attribution

This repository does not currently declare a software license.

Map data and map tiles are provided by OpenStreetMap contributors. Nominatim and Overpass are external OpenStreetMap services and are subject to their own usage policies and rate limits.
