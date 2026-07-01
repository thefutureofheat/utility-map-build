#!/usr/bin/env bash
# Start the energymap dev server and open the map in the browser.

PORT=${1:-8000}
URL="http://localhost:${PORT}/outputs/maps/energy-map_0218_3.html"
DIR="$(cd "$(dirname "$0")" && pwd)"

# Kill any existing server on this port
lsof -ti tcp:${PORT} | xargs kill -9 2>/dev/null

# Start server in background
python3 "${DIR}/serve.py" ${PORT} &
SERVER_PID=$!

# Wait briefly for it to come up, then open the browser
sleep 0.5
open "${URL}"

echo "Server PID ${SERVER_PID} — ${URL}"
echo "Press Ctrl+C to stop."

# Keep script alive so Ctrl+C kills the server cleanly
wait ${SERVER_PID}
