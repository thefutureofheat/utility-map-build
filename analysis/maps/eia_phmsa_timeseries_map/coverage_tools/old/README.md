# coverage_tools/old/

One-off investigations, kept for reference. Each either reads a `/tmp` scratch file that no
longer exists, or a folder that has since been reorganised, so none will run as-is.

`gap_audit.py` reads the retired `merging eia phmsa geojson/` folder. `gaps.py`,
`mk_shortlist.py` and `pred_candidates.py` expect staged files under `/tmp`. `mvt.py` and
`rangeserver.py` are small dev utilities from before the tileset moved to R2.
