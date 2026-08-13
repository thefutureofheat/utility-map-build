#!/usr/bin/env python3
"""Confirm the live site is serving what origin/main says it should.

Why this does NOT use the Pages builds API
------------------------------------------
The routine used to be: poll `gh api repos/thefutureofheat/utility-map/pages/builds`
until the newest build reads "built", then spot-check a file. Both halves were wrong.

  - The poll exits immediately when a COMPLETED build already exists, because it only
    ever inspects the newest record. So it reported success against the PREVIOUS
    commit and looked like it had waited.
  - The API does not necessarily record the deploy at all. Commit 27cf67f served
    correctly with no build listed for it, apparently because Pages moved this repo to
    an Actions-based deploy. A missing record was being read as a failed deploy.

The builds API is a proxy for the thing we care about. This checks the thing itself:
every deployed file's byte length as served, against the same file in origin/main.
That distinguishes all three states the old routine confused — deploy landed, deploy
still pending, and browser cache — because it never reads a cache and never trusts a
status field.

Sizes come from HEAD with `Accept-Encoding: identity`, so nothing is downloaded; the
71 MB timeseries JSON is checked as cheaply as index.html.

A size match is not a hash match. It is enough here because the failure this guards
against is a stale FILE, not a corrupted one, and every deploy so far has changed
length. Pass --hash to fetch bodies and compare md5 when that matters.

Usage:
    python3 s12_verify_deploy.py                 # check once
    python3 s12_verify_deploy.py --wait          # poll until it matches, or time out
    python3 s12_verify_deploy.py --hash          # download and compare md5 as well
"""
import hashlib
import subprocess
import sys
import time
import urllib.error
import urllib.request

from s11_deploy import MANIFEST, REPO

BASE = "https://thefutureofheat.github.io/utility-map"
WAIT_TIMEOUT_S = 600
POLL_EVERY_S = 15


def expected_bytes(name):
    """Byte length of docs/<name> at origin/main, or None if it is not tracked there."""
    r = subprocess.run(["git", "-C", REPO, "show", f"origin/main:docs/{name}"],
                       capture_output=True)
    return len(r.stdout) if r.returncode == 0 else None


def expected_md5(name):
    r = subprocess.run(["git", "-C", REPO, "show", f"origin/main:docs/{name}"],
                       capture_output=True)
    return hashlib.md5(r.stdout).hexdigest() if r.returncode == 0 else None


def live_bytes(name):
    """Served length, via HEAD so the body is never transferred."""
    req = urllib.request.Request(f"{BASE}/{name}", method="HEAD",
                                headers={"Accept-Encoding": "identity",
                                         "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            cl = r.headers.get("Content-Length")
            return int(cl) if cl is not None else None, r.status
    except urllib.error.HTTPError as e:
        return None, e.code
    except Exception as e:                                    # noqa: BLE001
        return None, str(e)


def live_md5(name):
    req = urllib.request.Request(f"{BASE}/{name}",
                                headers={"Accept-Encoding": "identity",
                                         "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return hashlib.md5(r.read()).hexdigest()


def check(do_hash):
    """Return (ok, lines). Every MANIFEST file is checked, not just index.html."""
    ok, lines = True, []
    for name in sorted(MANIFEST):
        want = expected_bytes(name)
        got, status = live_bytes(name)
        if want is None:
            # MANIFEST declares this file as deployed, but origin/main has no copy — so it
            # was never committed, or never pushed. Silently skipping would hide exactly the
            # drift s11_deploy.py's MANIFEST exists to prevent.
            lines.append(f"  {name:<28} NOT IN origin/main — declared but never pushed")
            ok = False
            continue
        if got is None:
            lines.append(f"  {name:<28} UNREACHABLE ({status})")
            ok = False
            continue
        if got != want:
            lines.append(f"  {name:<28} STALE  live {got:,} vs origin {want:,}")
            ok = False
            continue
        if do_hash:
            if live_md5(name) != expected_md5(name):
                lines.append(f"  {name:<28} SIZE OK but md5 DIFFERS")
                ok = False
                continue
            lines.append(f"  {name:<28} ok  {got:,} bytes, md5 matches")
        else:
            lines.append(f"  {name:<28} ok  {got:,} bytes")
    return ok, lines


def main():
    wait = "--wait" in sys.argv
    do_hash = "--hash" in sys.argv

    head = subprocess.run(["git", "-C", REPO, "rev-parse", "--short", "origin/main"],
                          capture_output=True, text=True).stdout.strip()
    print(f"Checking {BASE} against origin/main ({head})\n")

    deadline = time.time() + (WAIT_TIMEOUT_S if wait else 0)
    while True:
        ok, lines = check(do_hash)
        print("\n".join(lines))
        if ok or time.time() >= deadline:
            break
        left = int(deadline - time.time())
        print(f"\n  not yet — retrying in {POLL_EVERY_S}s ({left}s left)\n")
        time.sleep(POLL_EVERY_S)

    if ok:
        print("\nLive site matches origin/main.")
        return
    sys.exit("\nLive site does NOT match origin/main.\n"
             "If this persists, the deploy has not landed yet — re-run with --wait.\n"
             "Do not check pages/builds to decide: it exits on the previous commit's\n"
             "record and does not list Actions-based deploys at all.")


if __name__ == "__main__":
    main()
