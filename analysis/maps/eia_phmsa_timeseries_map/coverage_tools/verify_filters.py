#!/usr/bin/env python3
"""Evaluate the map's actual filter expressions against every polygon's real
tile properties, so visibility is verified for all 1286 features rather than
the handful I can click on.

The expressions are lifted verbatim from index.html; a tiny evaluator supports
just the operators they use (any / != / == / match / concat / to-string /
coalesce / get).
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
MAPD = os.path.abspath(os.path.join(HERE, ".."))
# the source of truth, not the deployed copy — utility-map/ is a separate repo and
# may not be cloned, whereas this file always exists
HTML = f"{MAPD}/eia_phmsa_map.html"

# tippecanoe keeps only properties that are present; mirror that by dropping Nones
TILE_KEYS = ["geo_NAME", "STATE", "TYPE", "geo_LOCATION", "match_type",
             "feature_type", "ID", "Name", "phmsa_OPERATOR_ID", "phmsa_STOP",
             "geo_phmsa_STOP"]


def ev(e, p):
    if not isinstance(e, list):
        return e
    op = e[0]
    if op == "get":
        return p.get(e[1])
    if op == "to-string":
        v = ev(e[1], p)
        return "" if v is None else (v if isinstance(v, str) else
                                    (repr(v) if not isinstance(v, bool) else str(v).lower()))
    if op == "coalesce":
        for a in e[1:]:
            v = ev(a, p)
            if v is not None:
                return v
        return None
    if op == "concat":
        return "".join("" if (v := ev(a, p)) is None else str(v) for a in e[1:])
    if op == "==":
        return ev(e[1], p) == ev(e[2], p)
    if op == "!=":
        return ev(e[1], p) != ev(e[2], p)
    if op == "any":
        return any(ev(a, p) for a in e[1:])
    if op == "match":
        val = ev(e[1], p)
        labels = e[2]
        if not isinstance(labels, list):
            labels = [labels]
        return e[3] if val in labels else e[4]
    raise ValueError(f"unsupported op {op}")


def main():
    tiled = json.load(open(f"{MAPD}/intermediate/eia176_phmsa_for_mapping.geojson"))
    pmap = json.load(open(f"{MAPD}/final/poly_map.json"))
    keys = list(pmap.keys())

    # expressions as the page builds them
    geoKey = ["concat", ["to-string", ["get", "geo_NAME"]], "|",
              ["to-string", ["coalesce", ["get", "geo_LOCATION"], ["get", "STATE"]]]]
    OLD = ["!=", ["get", "feature_type"], "geo_nomatch"]
    NEW = ["any", OLD, ["match", geoKey, keys, True, False]]

    # sanity: the html really contains these shapes
    html = open(HTML).read()
    assert '["!=", ["get", "feature_type"], "geo_nomatch"]' in html.replace("'", '"')
    # the layers are utilities-fill / utilities-stroke; an earlier version of the map
    # also had utilities-highlight, which no longer exists
    assert "overrideVisibilityFilter" in html and "utilities-fill" in html

    old_vis = new_vis = 0
    newly, wrongly = [], []
    for f in tiled["features"]:
        pr = {k: f["properties"].get(k) for k in TILE_KEYS
              if f["properties"].get(k) is not None}
        o, n = ev(OLD, pr), ev(NEW, pr)
        old_vis += bool(o)
        new_vis += bool(n)
        if n and not o:
            newly.append(f"{pr.get('geo_NAME')}|{pr.get('geo_LOCATION') or pr.get('STATE')}")
        if o and not n:
            wrongly.append(pr.get("geo_NAME"))

    print(f"polygons in tileset      : {len(tiled['features'])}")
    print(f"visible BEFORE fix       : {old_vis}")
    print(f"visible AFTER fix        : {new_vis}   (+{new_vis - old_vis})")
    print(f"newly visible            : {len(newly)}")
    print(f"lost visibility (must be 0): {len(wrongly)} {wrongly[:5]}")
    print(f"poly_map entries         : {len(keys)}")
    missing = sorted(set(keys) - set(newly))
    print(f"overrides NOT newly shown : {len(missing)}  <- expected 1 (NICOR, already visible)")
    for m in missing:
        print(f"    {m}")

    # highlight targeting: setHighlight builds ["==", geoKey, k]
    print("\nhighlight targeting:")
    for probe in ["WARNER ROBINS, CITY OF|GA", "DULUTH, CITY OF|MN"]:
        expr = ["==", geoKey, probe]
        hits = [f["properties"].get("geo_NAME") for f in tiled["features"]
                if ev(expr, {k: f["properties"].get(k) for k in TILE_KEYS
                             if f["properties"].get(k) is not None})]
        print(f"  {probe!r} -> {len(hits)} polygon(s) {hits}")


main()
