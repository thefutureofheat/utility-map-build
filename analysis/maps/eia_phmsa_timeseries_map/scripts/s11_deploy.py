#!/usr/bin/env python3
"""Publish the map: copy every deployed file from here into utility-map/docs/.

Why this exists
---------------
Deploying was hand-copying whichever files a given change had touched, which worked until
it didn't: docs/predecessor_map.json and docs/phmsa_predecessor_map.json sat stale through
eight separate merge changes, because they were not part of the built output I was in the
habit of copying. Nothing rendered wrong — the map does not fetch them — but the provenance
published beside the data described an older set of merges. The next file to drift might be
one the map does read.

So the set of deployed files is declared here, in one place, and the script fails rather
than deploying a partial set.

The check that matters
----------------------
MANIFEST is verified against what index.html actually fetches. Add a fetch() to the map
without adding the file here and this script fails, which is exactly the drift that
happened. That check is the point of the script; the copying is incidental.

Direction is per file, because it is not uniform:
  from_source   built or maintained here, copied into docs/
  docs_only     docs/ is the only copy — affordability.json has no source here, so it is
                verified present and never overwritten

Not handled here: utilities.pmtiles. It is served from R2, not from docs/, and is built by
s04_build_tiles.py and uploaded separately — 280 MB does not belong in the repo.

Usage:
    python3 s11_deploy.py            # report what would change
    python3 s11_deploy.py --write    # copy
    python3 s11_deploy.py --write --commit
"""
import hashlib, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, "..", "utility-map")
DOCS = os.path.join(REPO, "docs")

# docs/ filename -> source filename here, or None when docs/ is the only copy
MANIFEST = {
    "index.html":                 "../eia_phmsa_map.html",
    "phmsa_timeseries.json":      "../final/phmsa_timeseries.json",
    "eia_timeseries.json":        "../final/eia_timeseries.json",
    "poly_map.json":              "../final/poly_map.json",
    "id_map.json":                "../inputs/id_map.json",
    "incidents.json":             "../final/incidents.json",
    # provenance — not fetched by the map, published so the data can be audited
    "predecessor_map.json":       "../inputs/predecessor_map.json",
    "phmsa_predecessor_map.json": "../inputs/phmsa_predecessor_map.json",
    # Data Download, one file per state. Served by an <a download>, deliberately NOT
    # fetch()ed: fetched_by_map() below reads the fetch() argument literally, so the template
    # string a per-state fetch would need — `utility_data_${st}.csv` — could never match a
    # MANIFEST key, and every deploy would fail.
    # Adding a state means a line here AND its code in READY_STATES in eia_phmsa_map.html.
    "utility_data_NH.csv":        "../final/downloads/utility_data_NH.csv",
    "utility_data_WY.csv":        "../final/downloads/utility_data_WY.csv",
    "utility_data_AR.csv":        "../final/downloads/utility_data_AR.csv",
    # Column definitions for the download above. Linked from the panel, not fetched.
    "DATA_DICTIONARY.md":         "../DATA_DICTIONARY.md",
    # State-level energy-burden denominators. Was docs-only, because the only thing that
    # wrote it was smi-panel/merge_into_affordability.py editing the deployed copy in place
    # through a hardcoded absolute path — so docs/ WAS the only copy, and half its contents
    # had no build script anywhere. s09_build_affordability.py now rebuilds it from the three
    # resources/ panels, so it is an ordinary from_source entry like everything else.
    "affordability.json":         "../final/affordability.json",
}


def md5(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetched_by_map(html):
    return set(re.findall(r"""fetch\(\s*["'`]([^"'`]+)""", html))


def main():
    write  = "--write" in sys.argv
    commit = "--commit" in sys.argv
    fail = []

    if not os.path.isdir(DOCS):
        sys.exit(f"docs/ not found at {DOCS}\nClone the repo beside this script first.")

    src_html = os.path.join(HERE, MANIFEST["index.html"])
    if not os.path.exists(src_html):
        sys.exit(f"missing {src_html}")
    fetched = fetched_by_map(open(src_html, encoding="utf-8").read())

    # the check the drift needed: nothing the map loads may be absent from MANIFEST
    unlisted = sorted(f for f in fetched if f not in MANIFEST)
    if unlisted:
        fail.append("index.html fetches files that MANIFEST does not list — add them:\n"
                    + "".join(f"    {f}\n" for f in unlisted))

    print(f"{'file':<30}{'':<4}status")
    changed, missing = [], []
    for dest, src in sorted(MANIFEST.items()):
        dpath = os.path.join(DOCS, dest)
        tag = "  fetched" if dest in fetched else ""
        if src is None:
            if os.path.exists(dpath):
                print(f"  {dest:<28}  docs-only, present{tag}")
            else:
                print(f"  {dest:<28}  docs-only, MISSING{tag}")
                missing.append(dest)
            continue
        spath = os.path.join(HERE, src)
        if not os.path.exists(spath):
            print(f"  {dest:<28}  SOURCE MISSING ({src}){tag}")
            missing.append(src)
            continue
        if not os.path.exists(dpath) or md5(spath) != md5(dpath):
            print(f"  {dest:<28}  will update from {src}{tag}")
            changed.append((spath, dpath, dest))
        else:
            print(f"  {dest:<28}  in sync{tag}")

    orphans = sorted(f for f in os.listdir(DOCS)
                     if f not in MANIFEST and not f.startswith("."))
    if orphans:
        print("\nIn docs/ but not in MANIFEST — either add them or delete them:")
        for f in orphans:
            print(f"    {f}")

    if missing:
        fail.append("missing files:\n" + "".join(f"    {f}\n" for f in missing))
    if fail:
        print()
        sys.exit("DEPLOY FAILED\n\n" + "\n".join(fail))

    if not changed:
        print("\nEverything in sync — nothing to deploy.")
        return

    if not write:
        print(f"\n{len(changed)} file(s) would change. Re-run with --write to copy.")
        return

    for spath, dpath, dest in changed:
        shutil.copy2(spath, dpath)
        print(f"  copied {dest}")

    if commit:
        subprocess.run(["git", "-C", REPO, "add", "docs/"], check=True)
        msg = ("Deploy: " + ", ".join(d for _, _, d in changed)
               if len(changed) <= 4 else f"Deploy {len(changed)} files")
        subprocess.run(["git", "-C", REPO, "commit", "-q", "-m", msg], check=True)
        print(f"\nCommitted. Push with:  git -C '{REPO}' push origin main")
    else:
        print(f"\nCopied. Review and commit in {REPO}")


# Guarded so MANIFEST can be imported. s12_verify_deploy.py checks the live site against it,
# and duplicating the file list there would let the two drift apart.
if __name__ == "__main__":
    main()
