#!/usr/bin/env python3
"""CamCraft post coverage: one static page built from `gh` only (no AI).

Which machine controls CamCraft can post for, which ones have a ready issue, and where each one is: not filed yet,
open, being worked, a PR in review, merged (drafted), or supported (a real-machine run was reported). Source: the
tracking issue (TRACK, its sub-issues and its ranked family table) and every open `area:post` issue. Runs from cron.
Environment: CAMCRAFT_POSTS_OUT (default ~/dashboards/camcraft/posts.html), CAMCRAFT_POSTS_DEST (an rsync target;
empty = keep the page local).
"""
import datetime as dt, html, json, os, re, subprocess

R = "NeoTech/Camcraft"
TRACK = 6314
GH = next((p for p in ("/opt/homebrew/bin/gh", "/usr/local/bin/gh") if os.path.exists(p)), "gh")
OUT = os.path.expanduser(os.environ.get("CAMCRAFT_POSTS_OUT", "~/dashboards/camcraft/posts.html"))
DEST = os.environ.get("CAMCRAFT_POSTS_DEST", "")


def gh(*args):
    r = subprocess.run([GH, *args], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[:300])
    return json.loads(r.stdout) if r.stdout.strip() else []


def esc(s):
    return html.escape(str(s or ""), quote=True)


def publish(path, dest):
    if not dest:
        print(f"wrote {path} (set CAMCRAFT_POSTS_DEST to publish it)")
        return 0
    return subprocess.run(["rsync", "-q", "-e", "ssh -o BatchMode=yes", path, dest], capture_output=True,
                          text=True, timeout=60).returncode


def stage(issue, prs):
    """Where one post issue is, from GitHub only."""
    labels = {l["name"] for l in issue.get("labels", [])}
    if issue.get("state") == "CLOSED" or issue.get("state") == "closed":
        return ("supported", "supported") if "supported" in labels else ("drafted", "merged: drafted")
    if any(p["state"] == "OPEN" for p in prs) or "in-review" in labels:
        return ("review", "PR in review")
    if "claimed" in labels:
        return ("work", "being worked")
    if "blocked" in labels:
        return ("blocked", "blocked")
    return ("open", "open: free to pick")


def linked_prs(n):
    q = ('query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){issue(number:$n){timelineItems('
         'itemTypes:[CROSS_REFERENCED_EVENT],last:30){nodes{...on CrossReferencedEvent{source{...on PullRequest'
         '{number state url title}}}}}}}}')
    d = gh("api", "graphql", "-f", f"query={q}", "-f", "o=NeoTech", "-f", "r=Camcraft", "-F", f"n={n}")
    nodes = d["data"]["repository"]["issue"]["timelineItems"]["nodes"]
    seen, out = set(), []
    for x in nodes:
        s = x.get("source") or {}
        if s.get("number") and s["number"] not in seen:
            seen.add(s["number"]); out.append(s)
    return out


track = gh("issue", "view", str(TRACK), "-R", R, "--json", "title,body,url")
subs = gh("api", f"repos/{R}/issues/{TRACK}/sub_issues", "--paginate")
sub_nums = {s["number"] for s in subs}
area = gh("issue", "list", "-R", R, "--label", "area:post", "--state", "open", "--limit", "500",
          "--json", "number,title,labels,url,state,createdAt")
rows = []
for s in subs:
    prs = linked_prs(s["number"])
    k, txt = stage({"state": s["state"], "labels": s.get("labels", [])}, prs)
    rows.append((s["number"], s["title"], s["html_url"], k, txt, prs, [l["name"] for l in s.get("labels", [])]))
bugs = [i for i in area if any(l["name"] == "bug" for l in i["labels"])]

# Ranked family table from the tracking issue body: | rank | family | ... |
fam = []
for line in track["body"].splitlines():
    c = [x.strip() for x in line.strip().strip("|").split("|")]
    if len(c) >= 4 and re.fullmatch(r"\d+(–\d+)?", c[0] or ""):
        fam.append(c)

ORDER = ["review", "work", "open", "blocked", "drafted", "supported"]
COL = {"review": "#8957e5", "work": "#d29922", "open": "#3fb950", "blocked": "#f85149", "drafted": "#58a6ff",
       "supported": "#2ea043"}
counts = {k: sum(1 for r in rows if r[3] == k) for k in ORDER}
now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def pill(k, t):
    return f'<span class="pill" style="background:{COL[k]}">{esc(t)}</span>'


trs = "".join(
    f'<tr><td><a href="{esc(u)}">#{n}</a></td><td>{esc(t)}</td><td>{pill(k, txt)}</td>'
    f'<td>{" ".join(f"<a href=\"{esc(p["url"])}\">#{p["number"]}</a> ({esc(p["state"].lower())})" for p in prs) or "-"}</td>'
    f'<td class="lab">{esc(", ".join(x for x in labs if x.startswith(("P", "effort"))))}</td></tr>'
    for n, t, u, k, txt, prs, labs in sorted(rows, key=lambda r: (ORDER.index(r[3]), r[0])))
btrs = "".join(f'<tr><td><a href="{esc(b["url"])}">#{b["number"]}</a></td><td>{esc(b["title"])}</td>'
               f'<td class="lab">{esc(", ".join(l["name"] for l in b["labels"] if l["name"].startswith("P")))}</td></tr>'
               for b in bugs) or '<tr><td colspan="3">none open</td></tr>'
ftrs = "".join("<tr>" + "".join(f"<td>{esc(x)}</td>" for x in c[:6]) + "</tr>" for c in fam)
summary = " · ".join(f'{pill(k, k)} {counts[k]}' for k in ORDER)

A = 'style="color:inherit;text-decoration:none;opacity:.8"'
NAV = ('<nav class="ccnav" aria-label="CamCraft dashboards" style="display:flex;flex-wrap:wrap;align-items:center;gap:4px 18px;'
       'margin:0;padding:10px max(16px,env(safe-area-inset-right,0px)) 10px max(16px,env(safe-area-inset-left,0px));'
       'font:13px/1.4 system-ui,-apple-system,Segoe UI,sans-serif;background:rgba(127,127,127,.08);border-bottom:1px solid rgba(127,127,127,.25)">'
       f'<span style="font-weight:700;letter-spacing:.02em">CamCraft</span><a href="./" {A}>PR board</a><a href="issues.html" {A}>Issues</a>'
       f'<a href="flow.html" {A}>Flow</a><a href="stats.html" {A}>Stats</a><a href="release.html" {A}>Next release</a>'
       f'<b style="font-weight:600">Posts</b><a href="compute.html" {A}>Compute</a></nav>')
THEME_BTNS = ('<span class="theme r" role="group" aria-label="Colour theme"><button type="button" data-t="light" aria-pressed="false">Light</button>'
              '<button type="button" data-t="auto" aria-pressed="true">Auto</button><button type="button" data-t="dark" aria-pressed="false">Dark</button></span>')
THEME_JS = ('<script>(function(){var r=document.documentElement,bs=[].slice.call(document.querySelectorAll(".theme button"));function cur(){var v=r.getAttribute("data-theme");'
            'return v==="light"||v==="dark"?v:"auto"}function show(){var c=cur();bs.forEach(function(b){b.setAttribute("aria-pressed",b.getAttribute("data-t")===c?"true":"false")})}'
            'bs.forEach(function(b){b.addEventListener("click",function(){var v=b.getAttribute("data-t");if(v==="auto"){r.removeAttribute("data-theme");try{localStorage.removeItem("theme")}catch(e){}}'
            'else{r.setAttribute("data-theme",v);try{localStorage.setItem("theme",v)}catch(e){}}show()})});show()})();</script>')
page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><script>try{{var t=localStorage.getItem("theme");if(t==="light"||t==="dark")document.documentElement.setAttribute("data-theme",t)}}catch(e){{}}</script><meta name="viewport" content="width=device-width, initial-scale=1">
<title>CamCraft post coverage</title><style>
:root{{--bg:#f6f7f9;--card:#fff;--fg:#1d2330;--mut:#667085;--line:#e3e6eb;--acc:#2f6fde}}
@media (prefers-color-scheme:dark){{:root:not([data-theme=light]){{--bg:#0f1218;--card:#171b23;--fg:#e6e9ef;--mut:#98a2b3;--line:#2a303b;--acc:#6ea0ff}}}}
:root[data-theme=dark]{{--bg:#0f1218;--card:#171b23;--fg:#e6e9ef;--mut:#98a2b3;--line:#2a303b;--acc:#6ea0ff}}
body{{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,-apple-system,Segoe UI,sans-serif}}
main{{max-width:1100px;margin:0 auto;padding:16px}}a{{color:var(--acc);text-decoration:none}}a:hover{{text-decoration:underline}}
header{{display:flex;flex-wrap:wrap;gap:12px;align-items:center}}h1{{margin:0;font-size:20px}}h2{{font-size:15px;margin:22px 0 8px}}
.sub{{color:var(--mut);font-size:13px}}.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}}
table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid var(--line);padding:6px 10px;text-align:left;vertical-align:top}}
tr:last-child td{{border-bottom:0}}th{{color:var(--mut);font-weight:600;font-size:12px}}
.pill{{display:inline-block;padding:1px 8px;border-radius:10px;color:#fff;font-size:12px;white-space:nowrap}}.lab{{color:var(--mut);font-size:12px}}
p.note{{margin:6px 0;color:var(--mut);font-size:13px;max-width:900px}}
.theme{{display:inline-flex;flex:0 0 auto;border:1px solid var(--line);border-radius:8px;overflow:hidden;background:var(--card)}}.theme button{{margin:0;padding:3px 9px;border:0;border-radius:0;background:transparent;color:var(--mut);font:inherit;font-size:12px;cursor:pointer}}.theme button+button{{border-left:1px solid var(--line)}}.theme button:hover{{color:var(--fg)}}.theme button[aria-pressed=true]{{background:var(--fg);color:var(--bg)}}.theme.r{{margin-left:auto}}
</style></head><body>{NAV}<main><header><h1>CamCraft post coverage</h1>
<span class="sub">tracking issue <a href="{esc(track["url"])}">#{TRACK}</a> · {len(rows)} post issues · updated <span class="ago" data-ts="{now}">{now}</span></span>{THEME_BTNS}</header>
<p class="note">One issue per machine control, each with a dialect sheet (codes, cycles, quirks, with manual pages), so anyone can
work it. A post is <b>drafted</b> when it merges and <b>supported</b> after a real-machine dry run is reported. Posts change G-code,
so each one merges only with the maintainer's word.</p>
<h2>Post issues ({len(rows)})</h2><p class="note">{summary}</p>
<div class="card"><table><tr><th>Issue</th><th>Control</th><th>Stage</th><th>PRs</th><th>Labels</th></tr>{trs}</table></div>
<h2>Post defects (open bugs, area:post)</h2><div class="card"><table><tr><th>Issue</th><th>Title</th><th>Priority</th></tr>{btrs}</table></div>
<h2>All control families, ranked</h2><p class="note">From the tracking issue: ranked by "a community owner can test it", then how
common the control is, then how much the knowledge graph holds. Families without an issue yet come in the next waves.</p>
<div class="card"><table><tr><th>Rank</th><th>Family</th><th colspan="4">Details (from #{TRACK})</th></tr>{ftrs}</table></div></main>
<script>(function(){{function t(){{document.querySelectorAll(".ago").forEach(function(e){{var m=Math.max(0,Math.round((Date.now()-Date.parse(e.dataset.ts))/60000));e.textContent=m<60?m+" min ago":Math.round(m/60)+" h ago"}})}}t();setInterval(t,30000)}})();</script>{THEME_JS}
</body></html>"""
os.makedirs(os.path.dirname(OUT), exist_ok=True)
open(OUT + ".tmp", "w").write(page)
os.replace(OUT + ".tmp", OUT)
raise SystemExit(publish(OUT, DEST))
