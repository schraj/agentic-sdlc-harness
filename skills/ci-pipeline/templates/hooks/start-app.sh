#!/usr/bin/env bash
# Start the NEW app from the CI build output and wait until it answers.
#   out/backend   `dotnet publish` output      out/frontend   built frontend files
# Start both in the background (e.g. `dotnet out/backend/<App>.dll` with ASPNETCORE_URLS, and a static server
# or the backend itself for the frontend), then poll until both answer; exit non-zero if they don't.
# The URLs must match the "new" target in e2e/targets.json.
#
# Splittable from the first commit: honour these, so several copies can run side by side (shards, a local run beside
# a dev server, ci/find-culprit.sh). Unset, use the CI defaults.
#   APP_PORT      the port the app listens on (the new target's address: NEW_BASE_URL=http://localhost:$APP_PORT)
#   DB_NAME       the database to create, migrate and seed on the database server, fresh
#   APP_PIDFILE   if set, append the process id of everything started here, one per line (stopped by these ids only)
echo "ci/start-app.sh is still the template stub: fill it in (see the ci-pipeline skill)" >&2
exit 1
