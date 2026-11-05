#!/usr/bin/env python3
"""Regenerate the automatic parts of my profile README and the stats images.

What it updates:
  README.md, between marker comments:
    FEATURED   cards for the featured projects in my portfolio's projects.json
    PROJECTS   every project, grouped by category, in collapsible sections
    RECENT     the five most recently updated public repos
  assets/:
    languages-{light,dark}.svg      top languages across my public repos

A repo appears under "All projects" when it is in projects.json or has one of
the category topics listed there (ai-ml, full-stack, mobile, algorithms).

Uses only the Python standard library. GITHUB_TOKEN is optional and only
raises the API rate limit.
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

USER = os.environ.get("PROFILE_USER", "Diggy-DB")
SITE = os.environ.get("PROFILE_SITE", "https://diggy-db.github.io")
PROJECTS_URL = f"https://raw.githubusercontent.com/{USER}/{USER}.github.io/main/src/data/projects.json"
ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
ASSETS = ROOT / "assets"
FONT = '-apple-system, BlinkMacSystemFont, &quot;Segoe UI&quot;, Helvetica, Arial, sans-serif'

THEMES = {
    "light": {"bg": "#ffffff", "border": "#d3dcd7", "ink": "#16211d", "muted": "#4e5e57",
              "accent": "#18453b", "track": "#e4ebe7"},
    "dark": {"bg": "#142c25", "border": "#2a453d", "ink": "#e3ece7", "muted": "#a1b5ad",
             "accent": "#8fd8b4", "track": "#1d3830"},
}


# ---------------------------------------------------------------- data access

def request(url: str, payload: dict | None = None):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": f"{USER}-profile-readme"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com"):
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)


def public_repos() -> list[dict]:
    """Public, non-fork repos, minus this profile repo and the portfolio site repo."""
    repos = request(f"https://api.github.com/users/{USER}/repos?per_page=100&type=owner")
    meta = {f"{USER}/{USER}".lower(), f"{USER}/{USER}.github.io".lower()}
    return [r for r in repos if not r["fork"] and not r["private"] and r["full_name"].lower() not in meta]


def languages(repos: list[dict]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for repo in repos:
        if repo["archived"]:
            continue
        for lang, size in request(repo["languages_url"]).items():
            totals[lang] = totals.get(lang, 0) + size
    return totals


# ------------------------------------------------------------- README blocks

def esc(text: str) -> str:
    return html.escape(text or "", quote=True)


def month_year(stamp: str | None) -> str:
    if not stamp:
        return ""
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).strftime("%b %Y")


def card(project: dict) -> str:
    image = project.get("cardImage") or project.get("poster") or project.get("image")
    page = f"{SITE}/projects/{project['slug']}/"
    parts = []
    if image:
        parts.append(f'<a href="{page}"><img src="{SITE}{image}" alt="{esc(project.get("imageAlt"))}" width="100%"></a>')
    parts.append(f'<h3><a href="{page}">{esc(project["name"])}</a></h3>')
    parts.append(f'<p>{esc(project["oneLiner"])}</p>')
    highlight = project.get("highlight")
    if highlight:
        parts.append(f'<p><strong>{esc(highlight["value"])}</strong> {esc(highlight["label"])}</p>')
    parts.append(f'<p><sub>{esc(", ".join(project["stack"][:6]))}</sub></p>')
    links = [f'<a href="{page}">Write-up</a>']
    if project.get("repo"):
        links.append(f'<a href="https://github.com/{project["repo"]}">Code</a>')
    else:
        links.append("Private team repo")
    parts.append("<p>" + " &nbsp;|&nbsp; ".join(links) + "</p>")
    return "\n".join(parts)


def featured_block(data: dict) -> str:
    featured = [p for p in data["projects"] if p.get("featured")]
    rows = []
    for i in range(0, len(featured), 2):
        pair = featured[i:i + 2]
        cells = "".join(f'<td width="50%" valign="top">\n\n{card(p)}\n\n</td>\n' for p in pair)
        if len(pair) == 1:
            cells += '<td width="50%" valign="top"></td>\n'
        rows.append(f"<tr>\n{cells}</tr>")
    return "<table>\n" + "\n".join(rows) + "\n</table>"


def all_projects(data: dict, repos: list[dict]) -> list[dict]:
    categories = {c["id"] for c in data["categories"]}
    by_name = {r["full_name"].lower(): r for r in repos}
    items, seen = [], set()
    for p in data["projects"]:
        repo = by_name.get((p.get("repo") or "").lower())
        if p.get("repo"):
            seen.add(p["repo"].lower())
        items.append({
            "name": p["name"], "category": p["category"], "text": p["oneLiner"],
            "url": f"https://github.com/{p['repo']}" if p.get("repo") else f"{SITE}/projects/{p['slug']}/",
            "page": f"{SITE}/projects/{p['slug']}/" if p.get("overview") else None,
            "lang": (repo or {}).get("language") or p["stack"][0],
            "stars": (repo or {}).get("stargazers_count", 0),
            "updated": (repo or {}).get("pushed_at") or p.get("updated"),
            "private": not p.get("repo"),
        })
    for r in repos:
        topic = next((t for t in r.get("topics", []) if t in categories), None)
        if topic and r["full_name"].lower() not in seen and not r["archived"]:
            items.append({"name": r["name"], "category": topic, "text": r["description"] or "",
                          "url": r["html_url"], "page": None, "lang": r["language"],
                          "stars": r["stargazers_count"], "updated": r["pushed_at"], "private": False})
    return items


def projects_block(data: dict, repos: list[dict]) -> str:
    items = all_projects(data, repos)
    out = []
    for category in data["categories"]:
        group = sorted((i for i in items if i["category"] == category["id"]),
                       key=lambda i: i["updated"] or "", reverse=True)
        if not group:
            continue
        lines = []
        for i in group:
            meta = [m for m in (i["lang"], f"★ {i['stars']}" if i["stars"] else "",
                                f"updated {month_year(i['updated'])}" if i["updated"] else "",
                                "private team repo" if i["private"] else "") if m]
            extra = f" ([write-up]({i['page']}))" if i["page"] and not i["private"] else ""
            lines.append(f"- **[{i['name']}]({i['url']})**: {i['text']}{extra} <sub>{', '.join(meta)}</sub>")
        noun = "project" if len(group) == 1 else "projects"
        out.append(f"<details>\n<summary><b>{category['label']}</b> ({len(group)} {noun})</summary>\n\n"
                   + "\n".join(lines) + "\n\n</details>")
    return "\n".join(out)


def recent_block(data: dict, repos: list[dict]) -> str:
    text = {p["repo"].lower(): p["oneLiner"] for p in data["projects"] if p.get("repo")}
    latest = sorted(repos, key=lambda r: r["pushed_at"] or "", reverse=True)[:5]
    lines = []
    for r in latest:
        about = r["description"] or text.get(r["full_name"].lower(), "")
        about = f": {about}" if about else ""
        lines.append(f"- [{r['name']}]({r['html_url']}){about} <sub>{month_year(r['pushed_at'])}</sub>")
    return "\n".join(lines)


def replace_block(readme: str, marker: str, body: str) -> str:
    pattern = re.compile(rf"(<!-- {marker}:START -->)(.*?)(<!-- {marker}:END -->)", re.S)
    if not pattern.search(readme):
        raise SystemExit(f"README is missing the {marker} markers")
    return pattern.sub(lambda m: f"{m.group(1)}\n{body}\n{m.group(3)}", readme)


# ------------------------------------------------------------------ SVG images

def svg(width: int, height: int, title: str, theme: dict, body: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">\n'
            f'<title>{esc(title)}</title>\n'
            f'<style>text{{font-family:{FONT}}}</style>\n'
            f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10" '
            f'fill="{theme["bg"]}" stroke="{theme["border"]}"/>\n{body}</svg>\n')


def languages_svg(totals: dict[str, int], theme: dict) -> str:
    top = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:6]
    total = sum(totals.values()) or 1
    width, row = 820, 34
    height = 64 + row * len(top)
    body = f'<text x="24" y="38" font-size="17" font-weight="700" fill="{theme["ink"]}">Top languages by code size</text>\n'
    bar_x, bar_w = 190, 520
    for i, (lang, size) in enumerate(top):
        y = 64 + i * row
        pct = size / total * 100
        body += (f'<text x="24" y="{y + 15}" font-size="15" fill="{theme["ink"]}">{esc(lang)}</text>\n'
                 f'<rect x="{bar_x}" y="{y + 3}" width="{bar_w}" height="14" rx="7" fill="{theme["track"]}"/>\n'
                 f'<rect x="{bar_x}" y="{y + 3}" width="{max(4, bar_w * pct / 100):.1f}" height="14" rx="7" fill="{theme["accent"]}"/>\n'
                 f'<text x="{width - 24}" y="{y + 15}" font-size="15" text-anchor="end" fill="{theme["muted"]}">{pct:.1f}%</text>\n')
    title = "Top languages: " + ", ".join(f"{l} {s / total * 100:.0f}%" for l, s in top)
    return svg(width, height, title, theme, body)


def write_if_changed(path: Path, text: str) -> bool:
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.write_text(text, encoding="utf-8")
    print(f"updated {path.relative_to(ROOT)}")
    return True


# ------------------------------------------------------------------------ main

def main() -> int:
    try:
        repos = public_repos()
        data = request(PROJECTS_URL)
    except (urllib.error.URLError, json.JSONDecodeError) as error:
        print(f"Could not load data: {error}", file=sys.stderr)
        return 1

    readme = README.read_text(encoding="utf-8")
    readme = replace_block(readme, "FEATURED", featured_block(data))
    readme = replace_block(readme, "PROJECTS", projects_block(data, repos))
    readme = replace_block(readme, "RECENT", recent_block(data, repos))
    write_if_changed(README, readme)

    ASSETS.mkdir(exist_ok=True)
    totals = languages(repos)
    for name, theme in THEMES.items():
        write_if_changed(ASSETS / f"languages-{name}.svg", languages_svg(totals, theme))
    return 0


if __name__ == "__main__":
    sys.exit(main())
