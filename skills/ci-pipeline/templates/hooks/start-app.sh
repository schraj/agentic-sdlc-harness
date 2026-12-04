#!/usr/bin/env bash
# Start the NEW app from the CI build output and wait until it answers.
#   out/backend   `dotnet publish` output      out/frontend   built frontend files
# Start both in the background (e.g. `dotnet out/backend/<App>.dll` with ASPNETCORE_URLS, and a static server
# or the backend itself for the frontend), then poll until both answer; exit non-zero if they don't.
# The URLs must match the "new" target in e2e/targets.json.
echo "ci/start-app.sh is still the template stub: fill it in (see the ci-pipeline skill)" >&2
exit 1
