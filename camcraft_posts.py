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

page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CamCraft post coverage</title><style>
body{{font:14px/1.45 system-ui,sans-serif;margin:0;background:#0d1117;color:#c9d1d9}}a{{color:#58a6ff}}
header{{padding:12px 16px;border-bottom:1px solid #30363d}}h1{{font-size:18px;margin:0}}h2{{font-size:15px;margin:18px 16px 6px}}
.sub{{color:#8b949e;font-size:12px}}table{{border-collapse:collapse;margin:0 16px 8px;width:calc(100% - 32px)}}
td,th{{border-bottom:1px solid #21262d;padding:5px 8px;text-align:left;vertical-align:top}}th{{color:#8b949e;font-weight:600}}
.pill{{display:inline-block;padding:1px 8px;border-radius:10px;color:#fff;font-size:12px}}.lab{{color:#8b949e;font-size:12px}}
p.note{{margin:6px 16px;color:#8b949e;font-size:12px;max-width:900px}}nav a{{margin-right:12px}}
</style></head><body><header><h1>CamCraft post coverage</h1>
<div class="sub">nav: <nav style="display:inline"><a href="./">PR board</a><a href="issues.html">issues</a><a href="stats.html">stats</a></nav>
· tracking issue <a href="{esc(track["url"])}">#{TRACK}</a> · rebuilt <span class="ago" data-ts="{now}">{now}</span> UTC</div></header>
<p class="note">One issue per machine control, each with a dialect sheet (codes, cycles, quirks, with manual pages), so anyone can
work it. A post is <b>drafted</b> when it merges and <b>supported</b> after a real-machine dry run is reported. Posts change G-code,
so each one merges only with the maintainer's word.</p>
<h2>Post issues ({len(rows)})</h2><p class="note">{summary}</p>
<table><tr><th>Issue</th><th>Control</th><th>Stage</th><th>PRs</th><th>Labels</th></tr>{trs}</table>
<h2>Post defects (open bugs, area:post)</h2><table><tr><th>Issue</th><th>Title</th><th>Priority</th></tr>{btrs}</table>
<h2>All control families, ranked</h2><p class="note">From the tracking issue: ranked by "a community owner can test it", then how
common the control is, then how much the knowledge graph holds. Families without an issue yet come in the next waves.</p>
<table><tr><th>Rank</th><th>Family</th><th colspan="4">Details (from #{TRACK})</th></tr>{ftrs}</table>
<script>(function(){{function t(){{document.querySelectorAll(".ago").forEach(function(e){{var m=Math.max(0,Math.round((Date.now()-Date.parse(e.dataset.ts))/60000));e.textContent=m<60?m+" min ago":Math.round(m/60)+" h ago"}})}}t();setInterval(t,30000)}})();</script>
</body></html>"""
os.makedirs(os.path.dirname(OUT), exist_ok=True)
open(OUT + ".tmp", "w").write(page)
os.replace(OUT + ".tmp", OUT)
raise SystemExit(publish(OUT, DEST))
