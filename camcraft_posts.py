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
        return ("supported", "machine-tested") if "supported" in labels else ("drafted", "in CamCraft · not machine-tested")
    if any(p["state"] == "OPEN" for p in prs) or "in-review" in labels:
        return ("review", "PR in review")
    if "claimed" in labels:
        return ("work", "being worked")
    if "blocked" in labels:
        return ("blocked", "blocked")
    return ("open", "open: free to pick")


def works_on(pr, n):
    """True when the PR says that it works on issue n: its title names #n, or its body has "Fixes #n", "Refs #n" or a
    list after such a word. A bare mention is not work: #6903 (Brother CNC-A00) names #1980 (C00/D00) only to say
    that it is another control, and #7301 (Fanuc) only compares with the Centroid post #6316."""
    if re.search(rf"#{n}\b", pr.get("title") or ""):
        return True
    word = r"(?:fix(?:es|ed)?|close[sd]?|resolve[sd]?|refs?|references|part of|implements?|issues?)"
    return bool(re.search(rf"\b{word}\b:?\s*(?:(?:NeoTech/Camcraft)?#\d+(?:\s*,\s*|\s+and\s+|\s+))*(?:NeoTech/Camcraft)?#{n}\b",
                          pr.get("body") or "", re.I))


def linked_prs_all(nums):
    """linked_prs for many issues, 40 per GraphQL request (aliases)."""
    out = {}
    frag = ('timelineItems(itemTypes:[CROSS_REFERENCED_EVENT],last:30){nodes{...on CrossReferencedEvent{source{...on PullRequest'
            '{number state url title body}}}}}')
    for i in range(0, len(nums), 40):
        part = nums[i:i + 40]
        q = 'query{repository(owner:"NeoTech",name:"Camcraft"){' + " ".join(
            f"i{n}:issue(number:{int(n)}){{{frag}}}" for n in part) + "}}"
        d = gh("api", "graphql", "-f", f"query={q}")
        repo = d["data"]["repository"]
        for n in part:
            seen, lst = set(), []
            for x in ((repo.get(f"i{n}") or {}).get("timelineItems") or {}).get("nodes", []):
                src = x.get("source") or {}
                if src.get("number") and src["number"] not in seen and works_on(src, n):
                    seen.add(src["number"]); lst.append(src)
            out[n] = lst
    return out

track = gh("issue", "view", str(TRACK), "-R", R, "--json", "title,body,url")
subs = gh("api", f"repos/{R}/issues/{TRACK}/sub_issues", "--paginate")
sub_nums = {s["number"] for s in subs}
area = gh("issue", "list", "-R", R, "--label", "area:post", "--state", "open", "--limit", "500",
          "--json", "number,title,labels,url,state,createdAt")
rows = []
LINKED = linked_prs_all([s["number"] for s in subs])   # 2026-12-11: one GraphQL call per 40 issues, not one per issue (rate limits)
for s in subs:
    prs = LINKED.get(s["number"], [])
    k, txt = stage({"state": s["state"], "labels": s.get("labels", [])}, prs)
    rows.append((s["number"], s["title"], s["html_url"], k, txt, prs, [l["name"] for l in s.get("labels", [])]))
bugs = [i for i in area if any(l["name"] == "bug" for l in i["labels"])]

# Ranked family table from the tracking issue body (header row: family | controls in kg | facts | common | tester | rank)
fam, hdr = [], None
for line in track["body"].splitlines():
    if not line.strip().startswith("|"):
        hdr = None if not line.strip() else hdr
        continue
    c = [x.strip() for x in line.strip().strip("|").split("|")]
    if c and c[0].lower() == "family":
        hdr = [h.lower() for h in c]; continue
    if hdr and not set(c[0]) <= set("-: ") and len(c) == len(hdr):
        fam.append(dict(zip(hdr, c)))
fam.sort(key=lambda f: int(re.match(r"\d+", f.get("rank", "99") or "99").group()) if re.match(r"\d+", f.get("rank", "") or "") else 99)
STOP = {"and", "the", "of", "post", "posts", "older", "gaps", "lathe", "mill", "mills", "classic"}


def keys(name):
    return [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9-]+", name) if w.lower() not in STOP][:2]


def _flat(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def belongs(f, title, num, strict=False):
    if strict == "explicit":   # 2026-12-11: a family row that names its issue (#N) owns it before any keyword pass
        return f"#{num}" in f["family"]
    # 2026-12-10: strict = the family's first word leads the issue's subject ("post: EMCO WinNC - Fanuc ..." is EMCO,
    # not FANUC); hyphens and spaces are ignored (WinPC-NC = WinPCNC). The loose pass (first word anywhere) runs after.
    if f"#{num}" in f["family"]:
        return True
    k = keys(f["family"])
    if not k:
        return False
    subj = re.sub(r"^\s*(posts?|machine file and post|post and machine)\s*:?\s*", "", title, flags=re.I)
    if strict:
        return _flat(subj).startswith(_flat(k[0]))
    return _flat(k[0]) in _flat(title)


ORDER = ["review", "work", "open", "blocked", "drafted", "supported"]
COL = {"review": "#8957e5", "work": "#d29922", "open": "#3fb950", "blocked": "#f85149", "drafted": "#58a6ff",
       "supported": "#2ea043"}
counts = {k: sum(1 for r in rows if r[3] == k) for k in ORDER}
now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def pill(k, t):
    return f'<span class="pill" style="background:{COL[k]}">{esc(t)}</span>'


used, got = set(), {i: ([], []) for i in range(len(fam))}
for strict in ("explicit", True, False):   # 2026-12-10: subject-leading matches first, so a broad family cannot take them
    for i, f in enumerate(fam):
        mine = [r for r in rows if r[0] not in used and belongs(f, r[1], r[0], strict)]
        bugs_f = [b for b in bugs if b["number"] not in used and belongs(f, b["title"], b["number"], strict)]
        used.update(r[0] for r in mine); used.update(b["number"] for b in bugs_f)
        got[i][0].extend(mine); got[i][1].extend(bugs_f)
groups = [(f, got[i][0], got[i][1]) for i, f in enumerate(fam)]
other = [r for r in rows if r[0] not in used]
other_bugs = [b for b in bugs if b["number"] not in used]


def issue_li(n, t, u, k, txt, prs, labs):
    pr = " ".join(f'<a href="{esc(p["url"])}">PR #{p["number"]}</a> ({esc(p["state"].lower())})' for p in prs)
    return (f'<li>{pill(k, txt)} <a href="{esc(u)}">#{n}</a> {esc(t)}'
            f'{" · " + pr if pr else ""} <span class="lab">{esc(", ".join(x for x in labs if x.startswith(("P", "effort"))))}</span></li>')


def bug_li(b):
    pr = ", ".join(l["name"] for l in b["labels"] if l["name"].startswith("P"))
    return f'<li><span class="pill" style="background:#cf222e">defect</span> <a href="{esc(b["url"])}">#{b["number"]}</a> {esc(b["title"])} <span class="lab">{esc(pr)}</span></li>'


def fam_card(f, mine, bugs_f):
    meta = " · ".join(x for x in (f"facts {f.get('facts (verified %)', '')}", f"common: {f.get('common in shops', '')}",
                                     f"tester: {f.get('tester', '')}") if x.split(" ", 1)[-1].split(": ")[-1].strip())
    items = "".join(issue_li(*r) for r in sorted(mine, key=lambda r: r[0])) + "".join(bug_li(b) for b in bugs_f)
    body = f"<ul>{items}</ul>" if items else '<p class="none">No issue yet: comes in a later wave.</p>'
    filed = "filed" if mine else "todo"
    return (f'<div class="fam {filed}"><div class="fh"><span class="rk">{esc(f.get("rank", ""))}</span>'
            f'<b>{esc(f["family"])}</b><span class="lab">{esc(meta)}</span></div>{body}</div>')


fams_html = "".join(fam_card(*g) for g in groups if g[1] or g[2]) + (
    "".join(fam_card({"family": "General post defects (not tied to one control)", "rank": ""}, other, other_bugs) for _ in [0]) if other or other_bugs else "")
todo_html = "".join(fam_card(*g) for g in groups if not g[1] and not g[2])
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
ul{{margin:0;padding:6px 12px 10px 34px}}li{{margin:3px 0}}.fam{{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:8px 0;overflow:hidden}}.fam.todo{{opacity:.85}}.fh{{display:flex;flex-wrap:wrap;gap:10px;align-items:baseline;padding:8px 12px;border-bottom:1px solid var(--line)}}.fam.todo .fh{{border-bottom:0}}.rk{{display:inline-block;min-width:22px;text-align:center;border-radius:6px;background:var(--line);font-size:12px;padding:0 4px}}.none{{margin:0;padding:0 12px 8px 46px;color:var(--mut);font-size:13px}}.fam.todo .none{{display:none}}p.note{{margin:6px 0;color:var(--mut);font-size:13px;max-width:900px}}
.theme{{display:inline-flex;flex:0 0 auto;border:1px solid var(--line);border-radius:8px;overflow:hidden;background:var(--card)}}.theme button{{margin:0;padding:3px 9px;border:0;border-radius:0;background:transparent;color:var(--mut);font:inherit;font-size:12px;cursor:pointer}}.theme button+button{{border-left:1px solid var(--line)}}.theme button:hover{{color:var(--fg)}}.theme button[aria-pressed=true]{{background:var(--fg);color:var(--bg)}}.theme.r{{margin-left:auto}}
</style></head><body>{NAV}<main><header><h1>CamCraft post coverage</h1>
<span class="sub">tracking issue <a href="{esc(track["url"])}">#{TRACK}</a> · {len(rows)} post issues · updated <span class="ago" data-ts="{now}">{now}</span></span>{THEME_BTNS}</header>
<p class="note">One issue per machine control, each with a dialect sheet (codes, cycles, quirks, with manual pages), so anyone can
work it. A post is <b>drafted</b> when it merges and <b>supported</b> after a real-machine dry run is reported. Posts change G-code,
so each one merges only with the maintainer's word.</p>
<h2>By control family: issues filed ({len(rows)} post issues)</h2><p class="note">{summary}</p>
{fams_html}
<h2>Not filed yet (next waves, in rank order)</h2><p class="note">Ranked by "a community owner can test it", then how common the
control is, then how much the knowledge graph holds.</p>
{todo_html}</main>
<script>(function(){{function t(){{document.querySelectorAll(".ago").forEach(function(e){{var m=Math.max(0,Math.round((Date.now()-Date.parse(e.dataset.ts))/60000));e.textContent=m<60?m+" min ago":Math.round(m/60)+" h ago"}})}}t();setInterval(t,30000)}})();</script>{THEME_JS}
</body></html>"""
os.makedirs(os.path.dirname(OUT), exist_ok=True)
open(OUT + ".tmp", "w").write(page)
os.replace(OUT + ".tmp", OUT)
raise SystemExit(publish(OUT, DEST))
