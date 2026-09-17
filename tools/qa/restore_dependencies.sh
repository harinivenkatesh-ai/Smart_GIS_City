#!/usr/bin/env bash
# Restore everything the sandbox wipes.
#
# The workspace snapshot does NOT keep installed packages, node_modules, the
# Playwright browser download, or running processes — a sandbox reset removes
# all of them while leaving the source tree intact. Run this after a reset, then
# start the two servers:
#
#   bash tools/qa/restore_dependencies.sh
#   cd backend  && python manage.py runserver 0.0.0.0:8000 --noreload
#   cd frontend && npm run dev -- --host 0.0.0.0 --port 5173
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
echo "project root: $ROOT"

echo "==> python dependency for the backend (Django is not persisted)"
pip install -q django==6.1.1

echo "==> frontend dependencies"
(cd "$ROOT/frontend" && npm install --silent)

echo "==> QA tooling: playwright + chromium (browser binary + OS libs)"
(cd "$ROOT/tools/qa" && npm install --silent)
(cd "$ROOT/tools/qa" && PLAYWRIGHT_BROWSERS_PATH="$HOME/.cache/ms-playwright" npx playwright install chromium)
(cd "$ROOT/tools/qa" && sudo -n npx playwright install-deps chromium 2>/dev/null \
  || (cd "$ROOT/tools/qa" && npx playwright install-deps chromium))

echo
echo "dependencies restored. Now start the two servers (see the header of this file)."
