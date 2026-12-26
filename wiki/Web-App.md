# Web Application

SvelteKit (Svelte 5) single-page app (SPA) with Flask.

```bash
pip install -r requirements.txt
python api.py                  # API + production SPA, http://localhost:5000
```

The DB is created automatically on first run if missing.

```bash
python api.py                  # terminal 1: JSON API on :5000 (SCIFIND_PORT to change)
cd web && bun install && bun run dev -- --port 5173   # terminal 2: Vite dev server
```

## Routes

| Route                               | Description                                          |
| ----------------------------------- | ---------------------------------------------------- |
| `/`                                 | Redirects to `/formulas`                             |
| `/formulas`                         | List of all formulas                                 |
| `/formula/<id>`                     | Formula details                                      |
| `/quantities`                       | List of all quantities                               |
| `/quantity/<id>`                    | Quantity details                                     |
| `/constant/<id>`                    | Constant details                                     |
| `/unit/<id>`                        | Unit details                                         |
| `/base-units`                       | Redirects to `/quantities?base_only=1` (base quantities)|
| `/search?q=<query>`                 | Search across formulas, quantities, units, constants |
| `/create`                           | Formula SQL builder and equation parser              |
| `/export?format=<fmt>`              | Download DB as `xlsx`, `ods`, `sql`, or `csv` (see Export below) |

## JSON API (`/api/*`)

All data flows through the JSON API; the SPA renders it client-side.

| Endpoint                        | Description                                          |
| ------------------------------- | ---------------------------------------------------- |
| `/api/bootstrap`                | UI strings, prefs, dimension symbols (loaded once)   |
| `/api/tree`                     | Topic tree                                           |
| `/api/formulas`, `/api/quantities` | List payloads (filter params as in the table below) |
| `/api/search`                   | Search results                                       |
| `/api/search-suggestions?q=`    | Autocomplete suggestions                             |
| `/api/quantities-filter`        | Quantity list for the filter chips                   |
| `/api/latex2unicode`, `/api/units-column`, `/api/filter-ids` | Renderer helpers |
| `/api/formula/<id>`, `/api/quantity/<id>`, `/api/constant/<id>`, `/api/unit/<id>` | Detail payloads |
| `/api/selection-preview`, `/api/selection-share`, `/api/selection-resolve` | Selection tokens |
| `/api/formula-tokens`, `/api/formula-parse`, `/api/quantity-fields` | Print-edit prefill/parse |
| `/api/create/preview`, `/api/create/token-sidebar`, `/api/create/languages`, `/api/create/build-sql` | Create-wizard helpers |

## Export

`/export?format=<fmt>` accepts `csv`, `xlsx`, `ods`, `sql` (default `csv`).

## Query Parameters

### Filtering (`/formulas`, `/quantities`)

| Name        | Parameter                            | Description                                     |
| ----------- | ------------------------------------ | ----------------------------------------------- |
| Tree        | `topics=id1,id2,...`                 | Restrict to tree's nodes (children included)    |
| Difficulty  | `difficulty_min`, `difficulty_max`   | Difficulty range 1-10                           |
| Dimension   | `<dim>_eq`, `<dim>_geq`, `<dim>_leq` | Dimension exponent filter (M, L, T, I, Θ, N, J) |
|             | `dim_mode=and\|or`                   | Do all or any dimensions match                  |
| Quantity    | `qty=id1,id2`                        | Formulas containing these quantities            |
|             | `qty_mode=and\|or`                   | Require all or any quantities                   |
| Base only   | `base_only=1`                        | Only base quantities (`/quantities`)            |
| Sort        | `sort=<key>`                         | Sort order                                      |
| Exclude all | `exclude_all=1`                      | Empty result set (nothing selected)             |
| Selection view | `sel=<token>`, `show_selected=1`   | Selected-only view (single opaque share token) |

### Pagination (`/formulas`, `/quantities`, `/search`)

| Parameter  | Description                                    |
| ---------- | ---------------------------------------------- |
| `page`     | Page number, starting at 1 (default `1`)       |
| `per_page` | Items per page, 1–500 (default `100`)          |

### Selection

`?sel=` is the source of truth for the selection, mirrored in an in-memory
store. Selection changes are re-encoded in the browser as an `s3.` JSON +
base64url token and written to the URL; a failed mint reverts the change.
Legacy `s2.`/server-issued tokens are resolved through
`GET /api/selection-resolve?sel=...`. Tokens encode id lists plus
custom/edited formulas and quantities, so shared links reproduce the
sender's view. `POST /api/selection-share` remains available to mint tokens
server-side. The print dialog posts the same payload to
`POST /api/selection-preview`. Select mode itself is session-scoped UI state.

### Sorting

`?sort=` accepts:

- `/formulas`: `id` (default), `name`, `diff_asc`, `diff_desc`, `topic_tree`, `topic_alpha`, `qty`
- `/quantities`: same except `qty`
- `/search`: `relevance` (default), plus all of the above

### Locale

`en-us` / `en-uk` / `cs-cz`.
Stored inside a session cookie.
Switchable via the settings menu.

### Dimensions Setting

Toggle how dimensions are shown via the settings menu:

- **Dimensions** `dim` (default): M, L, T, I, Θ, N, J
- **Variables** `var`: m, l, t, i, T, n, Iᵥ
- **Units** `unit`: kg, m, s, A, K, mol, cd

## Keyboard shortcuts

Press `?` anywhere (or Settings → Keyboard shortcuts) for the reference. Inspired by [Vim](https://vim.org) motions.

## Configuration

All optional environment variables:

| Variable                | Default                  |
| ----------------------- | ------------------------ |
| `SCIFIND_DB`            | `scifind.db`             |
| `SCIFIND_HOST`          | `127.0.0.1`              |
| `SCIFIND_PORT`          | `5000`                   |
| `SCIFIND_SECRET_KEY`    | auto-generated           |
| `SCIFIND_MAX_UPLOAD_MB` | `1`                      |
| `SCIFIND_COOKIE_SECURE` | off                      |
| `SCIFIND_GITHUB_REPO`   | `Creeperman3000/Scifind` |
