#!/usr/bin/env python3
"""Render the coverage report page from eia_coverage.csv / phmsa_coverage.csv.

Run coverage.py first, then this. Pass an output path, or it writes
coverage-report.html next to this script.

    python3 coverage.py && python3 mk_coverage_report.py [out.html]
"""
import json, os, sys
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "coverage-report.html")

e = pd.read_csv(os.path.join(HERE, "eia_coverage.csv"))
p = pd.read_csv(os.path.join(HERE, "phmsa_coverage.csv"))
m = e.merge(p, on="year", suffixes=("_e", "_p"))

DATA = [dict(y=int(r.year), ev=round(r.pct_e, 1), en=int(r.n_mapped_e), et=int(r.n_filers),
             ep=round(r.n_mapped_e / r.n_filers * 100, 1),
             pv=round(r.pct_p, 1), pn=int(r.n_mapped_p), pt=int(r.n_filings),
             pp=round(r.n_mapped_p / r.n_filings * 100, 1))
        for r in m.itertuples(index=False)]
last = DATA[-1]
n_e90 = int((e.pct >= 90).sum())
n_p90 = int((p.pct >= 90).sum())

DOC = """<title>Utility Map Data Coverage</title>
<style>
  .viz-root { color-scheme: light;
    --surface-1:#fcfcfb; --plane:#f9f9f7; --ink-1:#0b0b0b; --ink-2:#52514e;
    --ink-muted:#898781; --grid:#e1e0d9; --axis:#c3c2b7;
    --hairline:rgba(11,11,11,.10); --eia:#2a78d6; --phmsa:#eb6834;
    --warn-ink:#6b4a00; --warn-bg:rgba(250,178,25,.10); }
  @media (prefers-color-scheme: dark) { :root:where(:not([data-theme="light"])) .viz-root {
    color-scheme: dark; --surface-1:#1a1a19; --plane:#0d0d0d; --ink-1:#fff;
    --ink-2:#c3c2b7; --ink-muted:#898781; --grid:#2c2c2a; --axis:#383835;
    --hairline:rgba(255,255,255,.10); --eia:#3987e5; --phmsa:#d95926;
    --warn-ink:#fab219; --warn-bg:rgba(250,178,25,.08); } }
  :root[data-theme="dark"] .viz-root { color-scheme: dark; --surface-1:#1a1a19;
    --plane:#0d0d0d; --ink-1:#fff; --ink-2:#c3c2b7; --ink-muted:#898781;
    --grid:#2c2c2a; --axis:#383835; --hairline:rgba(255,255,255,.10);
    --eia:#3987e5; --phmsa:#d95926; --warn-ink:#fab219; --warn-bg:rgba(250,178,25,.08); }
  .viz-root { font-family:system-ui,-apple-system,"Segoe UI",sans-serif;
    background:var(--plane); color:var(--ink-1); margin:0; padding:28px 20px 56px;
    line-height:1.5; -webkit-font-smoothing:antialiased; }
  .wrap { max-width:980px; margin:0 auto; display:flex; flex-direction:column; gap:22px; }
  .eyebrow { font-size:11px; font-weight:650; letter-spacing:.09em; text-transform:uppercase;
    color:var(--ink-muted); margin:0 0 6px; }
  h1 { font-size:26px; line-height:1.2; font-weight:680; margin:0 0 8px;
    text-wrap:balance; letter-spacing:-.01em; }
  .lede { font-size:14px; color:var(--ink-2); margin:0; max-width:68ch; }
  .tiles { display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:12px; }
  .tile { background:var(--surface-1); border:1px solid var(--hairline); border-radius:8px;
    padding:13px 15px 15px; display:flex; flex-direction:column; gap:3px; }
  .tile-k { font-size:10.5px; font-weight:620; letter-spacing:.05em; text-transform:uppercase;
    color:var(--ink-muted); display:flex; align-items:center; gap:6px; }
  .swatch { width:9px; height:9px; border-radius:2px; flex:none; }
  .tile-v { font-size:29px; font-weight:660; letter-spacing:-.02em; line-height:1.1; }
  .tile-s { font-size:11.5px; color:var(--ink-2); }
  .card { background:var(--surface-1); border:1px solid var(--hairline); border-radius:10px;
    padding:17px 18px 12px; }
  .card-h { display:flex; justify-content:space-between; align-items:baseline; gap:14px;
    flex-wrap:wrap; margin-bottom:2px; }
  h2 { font-size:14.5px; font-weight:650; margin:0; letter-spacing:-.005em; }
  .card-sub { font-size:12px; color:var(--ink-2); margin:3px 0 0; max-width:76ch; }
  .legend { display:flex; gap:15px; font-size:11.5px; color:var(--ink-2); flex-wrap:wrap; }
  .legend span { display:inline-flex; align-items:center; gap:6px; white-space:nowrap; }
  .lg-line { width:15px; height:0; border-top-width:2px; border-top-style:solid; flex:none; }
  .plot { position:relative; margin-top:10px; }
  .plot svg { display:block; width:100%; height:auto; overflow:visible; }
  .gl { stroke:var(--grid); stroke-width:1; }
  .axl { stroke:var(--axis); stroke-width:1; }
  .tick { font-size:10.5px; fill:var(--ink-muted); font-variant-numeric:tabular-nums; }
  .dlabel { font-size:11px; font-weight:620; }
  .series { fill:none; stroke-width:2; stroke-linecap:round; stroke-linejoin:round; }
  .xhair { stroke:var(--axis); stroke-width:1; }
  .hdot { stroke:var(--surface-1); stroke-width:2; }
  .band { fill:var(--warn-bg); }
  .bandtxt { font-size:9.5px; fill:var(--warn-ink); font-weight:620; }
  .tip { position:absolute; pointer-events:none; opacity:0; transition:opacity .1s;
    background:var(--surface-1); border:1px solid var(--hairline); border-radius:6px;
    padding:7px 9px; font-size:11.5px; min-width:132px;
    box-shadow:0 3px 12px rgba(0,0,0,.16); z-index:5; }
  .tip.on { opacity:1; }
  .tip-y { font-weight:660; font-size:12px; margin-bottom:4px; font-variant-numeric:tabular-nums; }
  .tip-r { display:flex; align-items:center; gap:7px; justify-content:space-between; }
  .tip-r b { font-variant-numeric:tabular-nums; font-weight:640; }
  .tip-n { display:flex; align-items:center; gap:6px; color:var(--ink-2); }
  details { background:var(--surface-1); border:1px solid var(--hairline);
    border-radius:10px; padding:0 18px; }
  details[open] { padding-bottom:14px; }
  summary { cursor:pointer; padding:13px 0; font-size:13px; font-weight:620; list-style:none; }
  summary::-webkit-details-marker { display:none; }
  summary::before { content:"\\25B8  "; color:var(--ink-muted); }
  details[open] summary::before { content:"\\25BE  "; }
  .scroll { overflow-x:auto; }
  table { border-collapse:collapse; font-size:12px; width:100%; min-width:640px; }
  th,td { padding:5px 9px; text-align:right; border-bottom:1px solid var(--grid);
    font-variant-numeric:tabular-nums; white-space:nowrap; }
  th { font-size:10px; text-transform:uppercase; letter-spacing:.05em;
    color:var(--ink-muted); font-weight:620; border-bottom:1px solid var(--axis); }
  th:first-child,td:first-child { text-align:left; }
  tbody tr:hover { background:var(--plane); }
  td.dim { color:var(--ink-muted); }
  .note { font-size:12.5px; color:var(--ink-2); }
  .note h3 { font-size:12px; font-weight:640; color:var(--ink-1); margin:0 0 5px; }
  .note ul { margin:0; padding-left:18px; display:flex; flex-direction:column; gap:5px; }
  .note code { font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:11.5px;
    background:var(--plane); padding:1px 4px; border-radius:3px; }
  .flag { color:var(--warn-ink); font-weight:620; }
  .callout { border-left:3px solid var(--warn-ink); background:var(--warn-bg); }
  .callout h3 { font-size:13px; font-weight:660; margin:0 0 7px; color:var(--ink-1); }
  .callout p { font-size:12.5px; color:var(--ink-2); margin:0 0 7px; max-width:78ch; }
  .callout p:last-child { margin-bottom:4px; }
  .callout code { font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:11.5px;
    background:var(--surface-1); padding:1px 4px; border-radius:3px; }
  .callout b { color:var(--ink-1); }
  @media (prefers-reduced-motion:reduce) { .tip { transition:none; } }
  @media (forced-colors:active) { .series { stroke:CanvasText; }
    .tile,.card,details { border:1px solid CanvasText; } }
</style>

<div class="viz-root"><div class="wrap">
  <header>
    <p class="eyebrow">Pipeline audit &middot; EIA Form 176 &amp; PHMSA Annual Reports</p>
    <h1>How much of the source data actually reaches the map?</h1>
    <p class="lede">
      For every year, the share of reported source data joined to a service-territory
      polygon and therefore visible in the utility map. Both measures now sit near
      <b>95%</b> for 2024. Coverage by <em>operator count</em> stays lower than by volume:
      the map holds nearly all of the gas and pipe, but a long tail of very small
      municipal systems still has no polygon.
    </p>
  </header>

  <section class="tiles" id="tiles"></section>

  <section class="card callout">
    <h3>Two corrections behind these numbers</h3>
    <p>
      A sweep of every join &mdash; comparing each polygon's EIA customer count against its
      PHMSA service lines, since every premise needs a service line &mdash; found
      <b>Indiana Gas Company's 654,398 customers</b> attached to a polygon with 2,661
      service lines. Removing that mis-attribution cost about a point of EIA coverage.
      The figure had been inflated by counting those customers as mapped while they sat
      on the wrong territory, so the correction lowered the number and improved its
      accuracy at the same time.
    </p>
    <p>
      Two others came out of the same sweep: <b>Ohio Gas Co</b>, whose polygon carried
      Ohio Cumberland Gas (2,558 customers against 51,479 service lines), and
      <b>Tipton, Iowa</b>, paired with Titonka &mdash; a different town. All three are fixed.
      The ratio distribution is tight (median 0.90, 5th&ndash;95th percentile
      0.53&ndash;1.22), which is what made three outliers stand out from a thousand joins.
    </p>
    <p>
      Pulling the other way, a gap audit found <b>224 polygons on the map with no data
      attached</b> and filled <b>94</b> of them from same-state counterparts, which brings
      the EIA figure back to 95.2% and restores the years at or above 90% to 25 of 28.
      One candidate was refused: attaching Kinder Morgan Energy Partners to a Nebraska
      polygon would have added 28,470 miles of interstate pipeline &mdash; 8.6 services
      per mile, where a distribution utility runs 40 to 60 &mdash; to a distribution map.
    </p>
  </section>

  <section class="card">
    <div class="card-h">
      <div><h2>Coverage by volume and mileage</h2>
        <p class="card-sub">Share of each year's reported total that appears on the map.</p></div>
      <div class="legend" id="lg1"></div>
    </div>
    <div class="plot" id="p1"><div class="tip" id="t1"></div></div>
  </section>

  <section class="card">
    <div class="card-h">
      <div><h2>Coverage by operator count</h2>
        <p class="card-sub">Share of each year's filers on the map, weighting every utility equally regardless of size.</p></div>
      <div class="legend" id="lg2"></div>
    </div>
    <div class="plot" id="p2"><div class="tip" id="t2"></div></div>
  </section>

  <details>
    <summary>Data table</summary>
    <div class="scroll"><table>
      <thead><tr><th rowspan="2">Year</th>
        <th colspan="3">EIA &mdash; sales volume, all sectors</th>
        <th colspan="3">PHMSA &mdash; main mileage</th></tr>
      <tr><th>% vol.</th><th>mapped / filers</th><th>% filers</th>
          <th>% miles</th><th>mapped / filings</th><th>% filings</th></tr></thead>
      <tbody id="tb"></tbody>
    </table></div>
  </details>

  <section class="card note">
    <h3>Method &amp; caveats</h3>
    <ul>
      <li><b>&ldquo;On the map&rdquo;</b> means the entity is reachable from a polygon with
        geometry &mdash; matched on <code>ID</code>, via the <code>poly_map.json</code>
        override, via the <code>id_map</code> reverse lookup, or as a predecessor
        backfilled into a mapped successor.</li>
      <li><b>EIA metric:</b> sales volume, <code>LINE 1010&ndash;1060</code>,
        <code>ATYPE=VL</code>, <code>RKEY=1</code>. The denominator is restricted to
        distribution-type filers (those reporting residential or commercial customers
        that year), excluding interstate pipelines, LNG terminals and storage operators
        that will never have a distribution territory.</li>
      <li><b>PHMSA metric:</b> <code>MMILES_TOTAL</code>, counted at the <em>as-filed</em>
        level so one combined filing covering &ldquo;TX LA MS&rdquo; contributes its
        mileage once rather than three times. Restricted to 1997+, the range the
        pipeline ingests.</li>
      <li><span class="flag">2001&ndash;2002 EIA figures are unreliable.</span> The source
        file is truncated for those years &mdash; 567 unique filer IDs in 2001 against
        ~1,855 in surrounding years &mdash; so the dip reflects a gap in
        <code>all_data_176_labeled.csv</code>, not map coverage. Shaded on the first
        chart. It is also the single largest remaining gap: <b>74% of all EIA interior
        year-gaps are 2001&ndash;2002</b>, which is a data-acquisition problem rather than
        a mapping one.</li>
      <li><b>Predecessor mapping</b> carries a utility's history across renames and
        acquisitions. Where several predecessors merged into one successor their values
        are <em>summed</em>; the panel says so explicitly, since the figures for those
        years belong to no single name. A predecessor may carry a year window so an
        entry used to fill later years is not also summed into earlier ones.</li>
      <li>Polygon identity is resolved at runtime from <code>poly_map.json</code>
        (generated from <code>name_map.json</code>), so corrections ship as a small JSON
        rather than a rebuild of the 279&nbsp;MB tileset.</li>
      <li>Early years still trail because much of that volume belongs to utilities since
        merged or renamed, and to small municipal systems with no territory polygon.</li>
      <li><b>What is left is mostly a geometry problem, not a matching one.</b> 187
        correctly matched EIA/PHMSA pairs &mdash; about 90M Mcf of peak residential
        volume &mdash; have no territory boundary at all, so no amount of matching will
        place them. The largest is <b>Indiana Gas Company</b>: 639k service lines and
        13,577 miles with no polygon drawn. A further 129 polygons have no plausible
        filer on either side.</li>
    </ul>
  </section>
</div></div>

<script>
const DATA = __DATA__;
const SERIES = {
  p1:[{k:"ev",label:"EIA sales volume",cvar:"--eia",short:"EIA vol."},
      {k:"pv",label:"PHMSA main mileage",cvar:"--phmsa",short:"PHMSA mi."}],
  p2:[{k:"ep",label:"EIA filers",cvar:"--eia",short:"EIA filers"},
      {k:"pp",label:"PHMSA filings",cvar:"--phmsa",short:"PHMSA filings"}]};
const W=900,H=322,PAD={l:46,r:116,t:16,b:42};
const plotW=W-PAD.l-PAD.r, plotH=H-PAD.t-PAD.b, NS="http://www.w3.org/2000/svg", n=DATA.length;
const X=i=>PAD.l+(n===1?plotW/2:i*plotW/(n-1)), Y=v=>PAD.t+(1-v/100)*plotH;
const el=(t,a)=>{const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);return e;};
const cvar=v=>getComputedStyle(document.querySelector(".viz-root")).getPropertyValue(v).trim();

function drawChart(hostId,tipId,defs,opts){
  const host=document.getElementById(hostId), tip=document.getElementById(tipId);
  const svg=el("svg",{viewBox:`0 0 ${W} ${H}`,role:"img"});
  svg.setAttribute("aria-label",opts.aria);
  if(opts.band){
    const i0=DATA.findIndex(d=>d.y===opts.band[0]), i1=DATA.findIndex(d=>d.y===opts.band[1]);
    if(i0>-1&&i1>-1){
      const half=(plotW/(n-1))*0.5, x0=X(i0)-half, x1=X(i1)+half;
      svg.appendChild(el("rect",{class:"band",x:x0,y:PAD.t,width:x1-x0,height:plotH}));
      const tx=el("text",{class:"bandtxt",x:(x0+x1)/2,y:PAD.t+plotH-6,"text-anchor":"middle"});
      tx.textContent="source gap"; svg.appendChild(tx);
    }
  }
  for(let v=0;v<=100;v+=20){
    svg.appendChild(el("line",{class:v===0?"axl":"gl",x1:PAD.l,y1:Y(v),x2:PAD.l+plotW,y2:Y(v)}));
    const t=el("text",{class:"tick",x:PAD.l-9,y:Y(v)+3.5,"text-anchor":"end"});
    t.textContent=v+"%"; svg.appendChild(t);
  }
  DATA.forEach((d,i)=>{ if(d.y%4!==1&&i!==n-1)return;
    const t=el("text",{class:"tick",x:X(i),y:PAD.t+plotH+19,"text-anchor":"middle"});
    t.textContent=d.y; svg.appendChild(t); });
  const labels=[];
  defs.forEach(s=>{
    const pts=DATA.map((d,i)=>[i,d[s.k]]).filter(([,v])=>v!=null);
    let path=""; pts.forEach(([i,v],j)=>{path+=(j?"L":"M")+X(i)+" "+Y(v);});
    svg.appendChild(el("path",{class:"series",d:path,stroke:cvar(s.cvar)}));
    const [li,lv]=pts[pts.length-1];
    labels.push({x:X(li)+10,y:Y(lv),text:`${s.short} ${lv.toFixed(1)}%`,fill:cvar(s.cvar)});
  });
  const MIN_GAP=14; labels.sort((a,b)=>a.y-b.y);
  for(let i=1;i<labels.length;i++){
    const gap=labels[i].y-labels[i-1].y;
    if(gap<MIN_GAP){const push=(MIN_GAP-gap)/2; labels[i-1].y-=push; labels[i].y+=push;}
  }
  labels.forEach(L=>{const t=el("text",{class:"dlabel",x:L.x,y:L.y+4,fill:L.fill});
    t.textContent=L.text; svg.appendChild(t);});
  const xh=el("line",{class:"xhair",y1:PAD.t,y2:PAD.t+plotH,opacity:0}); svg.appendChild(xh);
  const dots=defs.map(s=>{const c=el("circle",{class:"hdot",r:4.5,fill:cvar(s.cvar),opacity:0});
    svg.appendChild(c); return c;});
  svg.appendChild(el("rect",{x:PAD.l-12,y:PAD.t,width:plotW+24,height:plotH,fill:"transparent"}));
  host.insertBefore(svg,tip);
  svg.addEventListener("pointermove",ev=>{
    const r=svg.getBoundingClientRect(), px=(ev.clientX-r.left)/r.width*W;
    let bi=0,bd=1e9; for(let i=0;i<n;i++){const d=Math.abs(X(i)-px); if(d<bd){bd=d;bi=i;}}
    const d=DATA[bi];
    xh.setAttribute("x1",X(bi)); xh.setAttribute("x2",X(bi)); xh.setAttribute("opacity",1);
    let rows="";
    defs.forEach((s,k)=>{const v=d[s.k];
      if(v==null){dots[k].setAttribute("opacity",0);return;}
      dots[k].setAttribute("cx",X(bi)); dots[k].setAttribute("cy",Y(v)); dots[k].setAttribute("opacity",1);
      rows+=`<div class="tip-r"><span class="tip-n"><i class="swatch" style="background:${cvar(s.cvar)}"></i>${s.label}</span><b>${v.toFixed(1)}%</b></div>`;});
    tip.innerHTML=`<div class="tip-y">${d.y}</div>${rows}${opts.extra?opts.extra(d):""}`;
    tip.classList.add("on");
    const tw=tip.offsetWidth, hw=host.clientWidth, cx=X(bi)/W*hw;
    tip.style.left=Math.max(0,Math.min(cx+14,hw-tw))+"px"; tip.style.top="6px";
  });
  svg.addEventListener("pointerleave",()=>{tip.classList.remove("on");
    xh.setAttribute("opacity",0); dots.forEach(c=>c.setAttribute("opacity",0));});
}
function legend(id,defs){document.getElementById(id).innerHTML=defs.map(s=>
  `<span><i class="lg-line" style="border-top-color:${cvar(s.cvar)}"></i>${s.label}</span>`).join("");}

const last=DATA[DATA.length-1];
document.getElementById("tiles").innerHTML=[
 {k:"EIA sales volume",v:last.ev,s:"of reported volume mapped",c:"--eia"},
 {k:"PHMSA main mileage",v:last.pv,s:"of reported miles mapped",c:"--phmsa"},
 {k:"EIA filers",v:last.ep,s:`${last.en} of ${last.et} utilities`,c:"--eia"},
 {k:"PHMSA filings",v:last.pp,s:`${last.pn} of ${last.pt} filings`,c:"--phmsa"},
].map(t=>`<div class="tile"><div class="tile-k"><i class="swatch" style="background:${cvar(t.c)}"></i>${t.k}</div>
  <div class="tile-v">${t.v.toFixed(1)}%</div><div class="tile-s">${t.s} &middot; ${last.y}</div></div>`).join("");
legend("lg1",SERIES.p1); legend("lg2",SERIES.p2);
drawChart("p1","t1",SERIES.p1,{band:[2001,2002],
  aria:"Line chart: share of EIA sales volume and PHMSA main mileage on the map, 1997 to 2024, both rising to about 95 percent."});
drawChart("p2","t2",SERIES.p2,{
  aria:"Line chart: share of EIA filers and PHMSA filings on the map, 1997 to 2024, both rising to about 76 to 81 percent.",
  extra:d=>`<div class="tip-r"><span class="tip-n">EIA</span><b>${d.en}/${d.et}</b></div><div class="tip-r"><span class="tip-n">PHMSA</span><b>${d.pn}/${d.pt}</b></div>`});
document.getElementById("tb").innerHTML=DATA.map(d=>{
  const dim=(d.y===2001||d.y===2002)?' class="dim"':'';
  return `<tr><td${dim}>${d.y}${dim?" *":""}</td><td${dim}>${d.ev.toFixed(1)}%</td>
    <td${dim}>${d.en} / ${d.et}</td><td${dim}>${d.ep.toFixed(1)}%</td>
    <td>${d.pv.toFixed(1)}%</td><td>${d.pn} / ${d.pt}</td><td>${d.pp.toFixed(1)}%</td></tr>`;
}).join("")+`<tr><td colspan="7" style="text-align:left;border:0;padding-top:9px;font-size:11px;color:var(--ink-muted)">* EIA source file truncated for 2001&ndash;2002; treat those EIA figures as unreliable.</td></tr>`;
</script>"""

doc = DOC.replace("__DATA__", json.dumps(DATA, separators=(",", ":")))
assert "__DATA__" not in doc
non_ascii = sorted({c for c in doc if ord(c) > 127})
assert not non_ascii, f"non-ascii would break on a mis-served charset: {non_ascii}"
open(OUT, "w").write(doc)
print(f"wrote {OUT}")
print(f"  {len(DATA)} years | 2024 EIA {last['ev']}% PHMSA {last['pv']}%"
      f" | years>=90%: EIA {n_e90}/{len(DATA)}, PHMSA {n_p90}/{len(DATA)}")
