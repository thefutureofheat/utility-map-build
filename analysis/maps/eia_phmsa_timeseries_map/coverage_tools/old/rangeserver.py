#!/usr/bin/env python3
"""Static file server that honours HTTP Range — python's http.server does not,
and PMTiles is entirely range requests, so it silently fails without this."""
import os, re, sys
from http.server import HTTPServer, SimpleHTTPRequestHandler


class RangeHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()

    def send_head(self):
        rng = self.headers.get("Range")
        if not rng:
            return super().send_head()
        path = self.translate_path(self.path)
        if not os.path.isfile(path):
            return super().send_head()
        m = re.match(r"bytes=(\d*)-(\d*)", rng.strip())
        if not m:
            return super().send_head()
        size = os.path.getsize(path)
        start = int(m.group(1)) if m.group(1) else 0
        end = int(m.group(2)) if m.group(2) else size - 1
        end = min(end, size - 1)
        if start > end:
            self.send_error(416)
            return None
        f = open(path, "rb")
        f.seek(start)
        self._remaining = end - start + 1
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(self._remaining))
        self.end_headers()
        return _Limited(f, self._remaining)


class _Limited:
    """File wrapper that stops after n bytes so copyfile sends only the range."""
    def __init__(self, f, n): self.f, self.n = f, n
    def read(self, sz=-1):
        if self.n <= 0: return b""
        if sz is None or sz < 0: sz = self.n
        d = self.f.read(min(sz, self.n)); self.n -= len(d); return d
    def close(self): self.f.close()


if __name__ == "__main__":
    port = int(sys.argv[1]); os.chdir(sys.argv[2])
    HTTPServer(("127.0.0.1", port), RangeHandler).serve_forever()
