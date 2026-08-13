#!/usr/bin/env python3
"""
Local development server for energymap.
Serves all project files with CORS headers so the HTML map can load
GeoJSON files from data/ without browser cross-origin errors.

Usage:
    python3 serve.py          # serves on http://localhost:8000
    python3 serve.py 8080     # custom port

Then open: http://localhost:8000/outputs/maps/energy-map_0218_3.html
"""

import sys
import os
from http.server import HTTPServer, SimpleHTTPRequestHandler

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8000

# Serve from the resources/ parent so both energymap/ and all_ng_data/ are accessible
os.chdir(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


class CORSRequestHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, format, *args):
        # Suppress noisy tile/asset requests; show only data file fetches
        path = args[0].split()[1] if args else ""
        if any(path.startswith(p) for p in ["/analysis/", "/resources/"]):
            super().log_message(format, *args)


print(f"Serving project root at http://localhost:{PORT}")
print(f"")
print(f"  ► EIA/PHMSA map:  http://localhost:{PORT}/analysis/maps/eia_phmsa_timeseries_map/eia_phmsa_map.html")
print(f"")
print(f"  (data) EIA/PHMSA GeoJSON:  http://localhost:{PORT}/analysis/maps/eia_phmsa_timeseries_map/eia176_phmsa_for_mapping.geojson")
print(f"  (data) Vintage map GeoJSON: http://localhost:{PORT}/resources/energymap/data/processed/gas_territories_phmsa_2024.geojson")
print("Press Ctrl+C to stop.\n")

HTTPServer(("", PORT), CORSRequestHandler).serve_forever()
