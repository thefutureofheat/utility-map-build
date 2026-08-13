#!/usr/bin/env python3
"""Minimal Mapbox Vector Tile reader — enough to list a feature's properties.

Only needs the protobuf wire format: Tile.layers=3, Layer.name=1, features=2,
keys=3, values=4; Feature.tags=2; Value.string=1.
"""
import gzip, sys


def varint(b, i):
    r = s = 0
    while True:
        x = b[i]; i += 1
        r |= (x & 0x7F) << s
        if not x & 0x80:
            return r, i
        s += 7


def fields(b):
    """Yield (field_number, wire_type, payload) for a protobuf message."""
    i = 0
    while i < len(b):
        k, i = varint(b, i)
        fn, wt = k >> 3, k & 7
        if wt == 0:
            v, i = varint(b, i); yield fn, wt, v
        elif wt == 2:
            n, i = varint(b, i); yield fn, wt, b[i:i + n]; i += n
        elif wt == 5:
            yield fn, wt, b[i:i + 4]; i += 4
        elif wt == 1:
            yield fn, wt, b[i:i + 8]; i += 8
        else:
            raise ValueError(f"wire type {wt}")


def value(b):
    for fn, wt, p in fields(b):
        if fn == 1: return p.decode("utf8", "ignore")
        if fn == 4: return p            # int64
        if fn == 5: return p            # uint64
        if fn == 6: return (p >> 1) ^ -(p & 1)  # sint64
        if fn == 7: return bool(p)
        if fn == 2:
            import struct; return struct.unpack("<f", p)[0]
        if fn == 3:
            import struct; return struct.unpack("<d", p)[0]
    return None


def layers(tile):
    for fn, wt, p in fields(tile):
        if fn != 3:
            continue
        name, keys, vals, feats = None, [], [], []
        for f2, w2, p2 in fields(p):
            if f2 == 1: name = p2.decode()
            elif f2 == 2: feats.append(p2)
            elif f2 == 3: keys.append(p2.decode("utf8", "ignore"))
            elif f2 == 4: vals.append(value(p2))
        yield name, keys, vals, feats


def feature_props(fbytes, keys, vals):
    tags = []
    for fn, wt, p in fields(fbytes):
        if fn == 2 and wt == 2:
            i = 0
            while i < len(p):
                v, i = varint(p, i); tags.append(v)
        elif fn == 2 and wt == 0:
            tags.append(p)
    out = {}
    for a, b in zip(tags[0::2], tags[1::2]):
        if a < len(keys) and b < len(vals):
            out[keys[a]] = vals[b]
    return out


if __name__ == "__main__":
    raw = open(sys.argv[1], "rb").read()
    try: raw = gzip.decompress(raw)
    except Exception: pass
    want = sys.argv[2] if len(sys.argv) > 2 else None
    for name, keys, vals, feats in layers(raw):
        print(f"layer '{name}': {len(feats)} features, {len(keys)} property keys")
        print("  keys:", keys)
        for fb in feats:
            pr = feature_props(fb, keys, vals)
            if want and want not in str(pr.get("geo_NAME", "")):
                continue
            print("  FEATURE:", {k: pr.get(k) for k in
                  ("geo_NAME", "geo_LOCATION", "STATE", "ID", "Name",
                   "phmsa_OPERATOR_ID", "phmsa_STOP", "geo_phmsa_STOP", "match_type")})
            if want:
                print("   all props:", pr)
