# Deployment preparation

Status: **ready to deploy, not deployed.** Django serves the API and React +
Vite produces the static light-theme application. There is no database or auth.

## 1. Current application surface

The frontend routes are `/`, `/explorer`, `/compare`, `/benchmarks`,
`/algorithms`, and `/about`. Explorer provides the interactive POI map, nearest,
range, point, and route queries, QueryTrace, Node Inspector, Quad Tree/R-Tree
overlays, and Dynamic Insertion. Inserted POIs are searchable immediately in
the in-memory indexes and are lost when the API process restarts.

## 2. Verified facts about the current code

| Item | State |
|---|---|
| Frontend API base URL | `frontend/src/api/client.js` reads `import.meta.env.VITE_API_BASE_URL`, default **empty** → the app calls relative `/api/...`. A production API origin can be supplied **at build time without editing source**. |
| Development behaviour | `npm run dev` keeps working: Vite proxies `/api` → `http://127.0.0.1:8000` (`frontend/vite.config.js`), and `frontend/.env.example` documents the variable. |
| Secrets in the repository | **None.** `SECRET_KEY` comes from `DJANGO_SECRET_KEY`; when it is absent Django generates a random per-process key, which is safe because the service keeps no sessions and no database. No `.env` file is committed. |
| CORS | `backend/config/settings.py` → `CORS_ALLOWED_ORIGINS`, `CORS_ALLOWED_ORIGIN_SUFFIXES`, methods `GET, POST, OPTIONS`, headers `Content-Type, Accept`. All env-driven. |
| Hosts | `DJANGO_ALLOWED_HOSTS` (default `localhost,127.0.0.1,0.0.0.0,[::1],.e2b.app`). |
| Debug | `GISCORE_DEBUG` (default **1**). Must be set to `0` in production. |
| Production build | `npm run build` → `frontend/dist` (verified: `dist/assets/index-*.js` ≈ 298 kB, `*.css` ≈ 31 kB). |
| Backend dependencies | `backend/requirements.txt` → Django 6.1.1 and gunicorn 23.0.0. |
| SPA routing | The app uses client-side routes (`/explorer`, `/compare`, `/benchmarks`, `/algorithms`, `/about`). The static host **must** rewrite unknown paths to `index.html`, or a page refresh on those URLs returns 404. |

---

## 3. Recommended topology — two origins (no backend change)

```
browser ──> static host  (frontend/dist)          https://app.example.com
        └──> Django API  (gunicorn :8000)         https://api.example.com
```

**API**

```bash
cd backend
pip install -r requirements.txt

export DJANGO_SECRET_KEY="$(python3 -c 'import secrets;print(secrets.token_urlsafe(50))')"
export GISCORE_DEBUG=0
export DJANGO_ALLOWED_HOSTS="api.example.com"
export CORS_ALLOWED_ORIGINS="https://app.example.com"
export CORS_ALLOWED_ORIGIN_SUFFIXES=""          # clear the sandbox .e2b.app default
export GISCORE_DATASET="demo"                   # or "curated"

gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 2
```

Because the engine is built once per process, use **one gunicorn worker per CPU at most** — each
worker builds its own copy of the indexes (≈2 000 POIs, cheap, but pointless to multiply).

**Frontend**

```bash
cd frontend
npm ci
VITE_API_BASE_URL="https://api.example.com" npm run build     # trailing slashes are stripped
# serve frontend/dist on any static host, with an SPA rewrite to index.html
```

**If the frontend and API end up on the same origin** (see §3), leave `VITE_API_BASE_URL`
empty and no CORS entry is needed.

---

## 4. Alternative — single origin (requires a small backend addition, NOT applied)

Django currently renders no HTML (`TEMPLATES = []`, no route for `index.html`), so it does not
serve the built frontend today. Making it do so is ~10 lines, but it touches `backend/`, which
the E3–E5 boundary put off limits, so **it was not applied**. If you want the single-process
deployment, apply this yourself:

```python
# backend/config/settings.py
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates",
              "DIRS": [REPO_ROOT / "frontend" / "dist"], "APP_DIRS": False,
              "OPTIONS": {"context_processors": []}}]
STATIC_URL = "assets/"                       # Vite emits dist/assets/
STATICFILES_DIRS = [REPO_ROOT / "frontend" / "dist" / "assets"]

# backend/config/urls.py  (last pattern, catches the client-side routes)
from django.views.generic import TemplateView
urlpatterns += [re_path(r"^(?!api/|assets/).*$", TemplateView.as_view(template_name="index.html"))]
```

Then `python manage.py collectstatic`, run gunicorn, and browse the API host directly — build
the frontend with an empty `VITE_API_BASE_URL` and no CORS configuration is needed.

---

## 5. Exact manual actions remaining (nothing can proceed without these values)

1. **Choose the two hostnames** (e.g. `app.example.com`, `api.example.com`) — or one, if you
   apply §3.
2. **Set the environment variables** listed in §3 on the host (they are not in the repository
   on purpose). Without `GISCORE_DEBUG=0` the API runs with Django debug pages enabled.
3. **Install the dependencies** from `backend/requirements.txt` and run the command in §3 —
   `manage.py runserver` is a development server and must not be exposed.
4. **Configure the SPA rewrite** on the static host (`try_files $uri /index.html` on Nginx,
   a `/* → /index.html` rewrite on Netlify/Vercel/`serve -s`).
5. **Smoke-test after deploying:** `/`, `/compare` (Run → IDENTICAL), `/benchmarks` (numbers
   present), `/algorithms`, `/about`, and a browser refresh on `/compare` (proves the rewrite).

No credentials, tokens or paid services are required. There is no database to migrate and no
secret to provision beyond `DJANGO_SECRET_KEY`.
