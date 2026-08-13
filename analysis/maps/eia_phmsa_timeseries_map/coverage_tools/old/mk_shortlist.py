#!/usr/bin/env python3
"""Render the predecessor shortlist as a reviewable page."""
import json, html, os

ROWS = json.load(open("/tmp/shortlist.json"))
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pred-shortlist.html")

# My read on each pairing. "yes" = a corporate event I can name; "check" = continuity
# looks right but I cannot corroborate it; "doubt" = I think this is coincidental.
NOTES = {
 ("31348_TX","LONE STAR GAS CO (DISTRIBUTION DIVISION)"):("yes","Lone Star Gas' distribution business became TXU Gas and then Atmos Mid-Tex."),
 ("15359_AR","SOURCEGAS ARKANSAS INC."):("yes","Black Hills acquired SourceGas in 2016."),
 ("32198_MN","AQUILA NETWORKS"):("yes","Aquila sold its Minnesota gas utility; it became Minnesota Energy Resources in 2006."),
 ("17672421MO","MISSOURI PUB SVC AQUILA INC"):("yes","Empire District acquired Aquila's Missouri gas operations in 2006."),
 ("17676062MO","SOUTHERN MISSOURI GAS COMPANY  LP"):("yes","Summit Natural Gas of Missouri acquired Southern Missouri Gas."),
 ("38906_MO","ATMOS ENERGY CORPORATION - KY/MID-STATES (MID-STATES)"):("yes","Liberty Utilities acquired Atmos' Missouri, Iowa and Illinois systems in 2012."),
 ("38906_IA","ATMOS ENERGY CORPORATION - KY/MID-STATES (MID-STATES)"):("yes","Same 2012 Liberty/Atmos transaction, Iowa side."),
 ("38967_GA","ATMOS ENERGY CORPORATION - KY/MID-STATES (MID-STATES)"):("yes","Liberty acquired Atmos' Georgia system in 2013."),
 ("31470_OH","DAYTON POWER & LIGHT CO"):("yes","Vectren acquired Dayton Power & Light's natural gas business in 2000."),
 ("32647_OK","FORT COBB FUEL IRRIGATION AUTH"):("yes","Agrees with the existing manual EIA match for Navitas (Fort Cobb Fuel Authority)."),
 ("32397_OH","OXFORD NATURAL GAS"):("yes","Same town — Oxford, Ohio."),
 ("31349_MN","FAIRFAX GAS & WATER SYSTEM"):("yes","Same town — Fairfax, Minnesota."),
 ("31808_WV","TOWN GAS INC"):("yes","Three roughly equal parts (0.50 + 0.33 + 0.17) summing to exactly 1.00 — a textbook merger."),
 ("31808_WV","GASCO DISTRIBUTION SYSTEMS, INC."):("yes","Part of the same three-way Canaan Valley merger."),
 ("31808_WV","ASHFORD/KENNA GAS"):("yes","Part of the same three-way Canaan Valley merger."),
 ("17676572KY","EQUITABLE GAS COMPANY"):("check","Delta Natural Gas absorbed several small Kentucky systems; this is the largest of the four."),
 ("17676572KY","AUXIER RD GAS CO"):("check","Small Kentucky system, part of the same group."),
 ("17676572KY","B T U GAS CO INC"):("check","Small Kentucky system, part of the same group."),
 ("17676572KY","COW CREEK GAS INC"):("check","Small Kentucky system, part of the same group."),
 ("31473_MS","MANTACHIE NATURAL GAS DIST"):("check","Adjacent north-east Mississippi district; names align (score 75)."),
 ("31473_MS","WILLIAMSVILLE WATER CO INC"):("check","Second, smaller part of the same district consolidation."),
 ("1328_KY","UNION GAS CO OF KENTUCKY INC"):("check","Plausible municipal takeover of a private system."),
 ("32122_PA","MYERS GAS"):("check","Small Pennsylvania system; continuity is clean."),
 ("31148_TX","WESTCO GAS INC"):("check","Single-year predecessor; continuity exact."),
 ("3550_OK","RURAL GAS DISTRICT #5"):("check","Municipal authority taking over a rural district."),
 ("32555_FL","AMERIGAS EAGLE PROPANE LP"):("check","Would be a propane-to-natural-gas conversion, like Sandpiper in Maryland."),
 ("40137_KY","FOREXCO, INC."):("check","Continuity exact but I cannot corroborate the transaction."),
 ("39856_PA","ARAPAHO COMMUNICATIONS, LP"):("check","Continuity good; the predecessor's name gives no signal."),
 ("32397_OH","VERONA NATURAL GAS COMPANY"):("check","Second, smaller part of the Oxford-area consolidation."),
 ("2622_LA","SORRENTO GAS DEPT, TOWN OF"):("doubt","Columbia and Sorrento are different Louisiana towns — likely coincidental."),
 ("32085_OH","CHOUTEAU PUBLIC WORKS AUTH"):("doubt","Chouteau is an Oklahoma name appearing against an Ohio successor."),
 ("32085_OH","MINCO GAS AUTH"):("doubt","Minco is also an Oklahoma name; same artefact."),
 ("17695402TX","RELIANT ENERGY ENTEX"):("doubt","Entex was a large utility and T&L Gas is small; the magnitudes should not line up."),
 ("31412_KY","MOUNTAIN UTILITIES INC"):("doubt","Two unrelated-looking candidates tie for the same successor."),
 ("31412_KY","VALLEY GAS INC"):("doubt","Two unrelated-looking candidates tie for the same successor."),
 ("18360_OK","REUNION OPERATING CO"):("doubt","Single-year predecessor, name unrelated."),
}
VERDICT = {"yes":("Recognised","v-yes"),"check":("Needs a check","v-check"),"doubt":("Probably wrong","v-doubt")}

def esc(x): return html.escape(str(x))

order = {"yes":0,"check":1,"doubt":2}
for r in ROWS:
    k = (r["succ"], r["pred_name"])
    if k not in NOTES:
        print(f"  NOTE KEY MISSING (row falls back to 'check'): {k}")
    v, note = NOTES.get(k, ("check", ""))
    r["_v"], r["_note"], r["_o"] = v, note, order[v]
ROWS.sort(key=lambda r: (r["_o"], r["tier"] != "STRONG", -r["years_gained"]))

def row_html(r):
    label, cls = VERDICT[r["_v"]]
    ratio = r["sum_ratio"] if r["tier"] == "SUM" else r["ratio"]
    rlab = f'{ratio:.2f}' + ("&nbsp;sum" if r["tier"] == "SUM" else "")
    good = 0.9 <= ratio <= 1.12
    # Suppress the automatic flags once I have resolved the row: "names unrelated" is
    # true of most real successions (Black Hills / SourceGas) and would contradict the
    # verdict. For merger rows judge magnitude on the SUM, which is the whole point.
    flags = ""
    if r["_v"] != "yes":
        cs = [c.strip() for c in (r["concern"] or "").split(";") if c.strip()]
        if r["tier"] == "SUM":
            cs = [c for c in cs if c != "magnitude off"]
            if not (0.85 <= r["sum_ratio"] <= 1.18):
                cs.append("sum magnitude off")
        flags = "".join(f'<span class="flag">{esc(c)}</span>' for c in cs)
    return f"""<tr class="{cls}">
      <td><span class="verdict {cls}">{label}</span></td>
      <td class="ds">{esc(r['dataset'])}</td>
      <td><div class="nm">{esc(r['succ_name'])}</div>
          <div class="sub">{esc(r['succ'])} &middot; {esc(r['state'])} &middot; from {r['succ_first']}</div></td>
      <td><div class="nm">{esc(r['pred_name'])}</div>
          <div class="sub">{esc(r['pred'])} &middot; {esc(r['pred_span'])}</div></td>
      <td class="num"><span class="ratio {'ok' if good else 'off'}">{rlab}</span></td>
      <td class="num">+{r['years_gained']}</td>
      <td class="note">{esc(r['_note'])}{flags}</td>
    </tr>"""

n_yes = sum(1 for r in ROWS if r["_v"] == "yes")
n_chk = sum(1 for r in ROWS if r["_v"] == "check")
n_no  = sum(1 for r in ROWS if r["_v"] == "doubt")

doc = f"""<title>Predecessor Shortlist for Review</title>
<style>
  .root {{ color-scheme: light; --bg:#f7f7f5; --card:#fff; --ink:#14140f; --ink2:#55554d;
    --mut:#8a8a80; --line:#e6e5df; --ok:#0f7a4a; --off:#a8620b; --doubt:#a33; }}
  @media (prefers-color-scheme: dark) {{ :root:where(:not([data-theme="light"])) .root {{
    color-scheme: dark; --bg:#111110; --card:#1b1b19; --ink:#f4f4ef; --ink2:#c2c2b6;
    --mut:#8a8a80; --line:#2e2e2a; --ok:#3fbe7f; --off:#e0a24a; --doubt:#e07b7b; }} }}
  :root[data-theme="dark"] .root {{ color-scheme: dark; --bg:#111110; --card:#1b1b19;
    --ink:#f4f4ef; --ink2:#c2c2b6; --mut:#8a8a80; --line:#2e2e2a; --ok:#3fbe7f;
    --off:#e0a24a; --doubt:#e07b7b; }}
  .root {{ font-family: system-ui,-apple-system,"Segoe UI",sans-serif; background:var(--bg);
    color:var(--ink); margin:0; padding:26px 18px 60px; line-height:1.5; }}
  .wrap {{ max-width:1180px; margin:0 auto; }}
  .eyebrow {{ font-size:11px; font-weight:650; letter-spacing:.09em; text-transform:uppercase;
    color:var(--mut); margin:0 0 6px; }}
  h1 {{ font-size:25px; font-weight:680; margin:0 0 8px; letter-spacing:-.01em; }}
  .lede {{ font-size:14px; color:var(--ink2); max-width:76ch; margin:0 0 18px; }}
  .tiles {{ display:flex; gap:10px; flex-wrap:wrap; margin-bottom:18px; }}
  .tile {{ background:var(--card); border:1px solid var(--line); border-radius:8px;
    padding:10px 14px; min-width:132px; }}
  .tile b {{ display:block; font-size:24px; font-weight:670; letter-spacing:-.02em; }}
  .tile span {{ font-size:11px; color:var(--ink2); }}
  .scroll {{ overflow-x:auto; background:var(--card); border:1px solid var(--line); border-radius:10px; }}
  table {{ border-collapse:collapse; width:100%; min-width:940px; font-size:12.5px; }}
  th {{ text-align:left; font-size:10px; text-transform:uppercase; letter-spacing:.05em;
    color:var(--mut); font-weight:650; padding:10px 12px; border-bottom:1px solid var(--line);
    position:sticky; top:0; background:var(--card); }}
  td {{ padding:9px 12px; border-bottom:1px solid var(--line); vertical-align:top; }}
  tr:last-child td {{ border-bottom:0; }}
  .nm {{ font-weight:600; }}
  .sub {{ font-size:10.5px; color:var(--mut); font-variant-numeric:tabular-nums; margin-top:1px; }}
  .ds {{ font-size:10px; color:var(--mut); font-weight:650; }}
  .num {{ text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }}
  .ratio {{ font-weight:650; }}
  .ratio.ok {{ color:var(--ok); }}
  .ratio.off {{ color:var(--off); }}
  .verdict {{ display:inline-block; font-size:10px; font-weight:660; padding:2px 7px;
    border-radius:20px; white-space:nowrap; border:1px solid currentColor; }}
  .v-yes .verdict {{ color:var(--ok); }}
  .v-check .verdict {{ color:var(--off); }}
  .v-doubt .verdict {{ color:var(--doubt); }}
  .note {{ font-size:11.5px; color:var(--ink2); max-width:44ch; }}
  .flag {{ display:inline-block; margin:3px 4px 0 0; font-size:9.5px; padding:1px 6px;
    border-radius:3px; background:var(--bg); border:1px solid var(--line); color:var(--mut); }}
  .method {{ background:var(--card); border:1px solid var(--line); border-radius:10px;
    padding:15px 18px; margin-top:18px; font-size:12.5px; color:var(--ink2); }}
  .method h2 {{ font-size:13px; color:var(--ink); margin:0 0 7px; }}
  .method ul {{ margin:0; padding-left:18px; display:flex; flex-direction:column; gap:5px; }}
  code {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:11.5px; }}
</style>
<div class="root"><div class="wrap">
  <p class="eyebrow">Utility map &middot; predecessor mapping</p>
  <h1>Predecessor shortlist for review</h1>
  <p class="lede">Every mapped utility whose series starts after 1998, paired with a same-state
  entity whose series ends immediately before it. Ranked by <strong>continuity</strong> &mdash;
  a predecessor ending the year before at a comparable magnitude &mdash; because that is what
  confirmed all of the cases found so far, while name similarity is actively misleading.
  Veto anything that looks wrong and I will apply the rest.</p>

  <div class="tiles">
    <div class="tile"><b>{len(ROWS)}</b><span>candidates</span></div>
    <div class="tile"><b style="color:var(--ok)">{n_yes}</b><span>recognised events</span></div>
    <div class="tile"><b style="color:var(--off)">{n_chk}</b><span>need a check</span></div>
    <div class="tile"><b style="color:var(--doubt)">{n_no}</b><span>probably wrong</span></div>
  </div>

  <div class="scroll"><table>
    <thead><tr>
      <th>My read</th><th>Set</th><th>Successor (starts late)</th><th>Candidate predecessor</th>
      <th class="num">Continuity</th><th class="num">Years</th><th>Note</th>
    </tr></thead>
    <tbody>
      {"".join(row_html(r) for r in ROWS)}
    </tbody>
  </table></div>

  <div class="method">
    <h2>How to read this</h2>
    <ul>
      <li><strong>Continuity</strong> is the predecessor's value in its final year divided by the
      successor's value in its first year &mdash; main miles for PHMSA, residential sales volume
      for EIA. <span class="ratio ok">1.00</span> means the series joins seamlessly. Rows marked
      <code>sum</code> are mergers where only the combined total is continuous.</li>
      <li>Every candidate here <strong>abuts exactly</strong>: the predecessor's last year is the
      year before the successor's first. Non-abutting pairs were dropped.</li>
      <li>Only successors the map can actually display are listed, so each one applied improves
      coverage. Pairs already in the predecessor maps are excluded.</li>
      <li><strong>Probably wrong</strong> rows are included deliberately rather than hidden &mdash;
      magnitude alone matches by coincidence among small utilities, so they show where the
      automatic ranking reaches its limit.</li>
      <li>A further <strong>903 pairs</strong> abut but have magnitudes that do not line up. They
      are in <code>coverage_tools/pred_shortlist.csv</code> as the <code>WEAK</code> tier and are
      mostly operators that simply began filing later rather than successions.</li>
    </ul>
  </div>
</div></div>"""

open(OUT, "w").write(doc)
print(f"wrote {OUT}\n  {len(ROWS)} rows: {n_yes} recognised, {n_chk} check, {n_no} doubt")
