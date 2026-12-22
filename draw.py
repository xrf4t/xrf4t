#!/usr/bin/env python3
"""Generate dark dotted SVG profile cards styled with neon yellow accents."""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.json"
OUT_DIR = ROOT / "img"
CACHE_PATH = ROOT / ".stats_cache.json"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    name
    login
    followers { totalCount }
    repositories(privacy: PUBLIC) { totalCount }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      totalPullRequestReviewContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
""".strip()

MONTH_SHORT = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]


def esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def fetch_github_stats(username: str) -> dict[str, Any]:
    """Fetch contribution stats via GITHUB_TOKEN, gh CLI, or local cache."""
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        payload = json.dumps(
            {"query": GRAPHQL_QUERY, "variables": {"login": username}}
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=payload,
            headers={
                "Authorization": f"bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": f"{username}-profile-svg-generator",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if data.get("data", {}).get("user"):
                    CACHE_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
                    return data["data"]["user"]
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            print(f"Warning: GraphQL HTTP fetch failed ({exc}); trying gh CLI...")

    try:
        res = subprocess.run(
            [
                "gh", "api", "graphql",
                "-f", f"login={username}",
                "-f", f"query={GRAPHQL_QUERY}",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=20,
        )
        data = json.loads(res.stdout)
        if data.get("data", {}).get("user"):
            CACHE_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
            return data["data"]["user"]
    except (FileNotFoundError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        print(f"Warning: gh CLI fetch failed ({exc}); checking cache...")

    if CACHE_PATH.exists():
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        if data.get("data", {}).get("user"):
            return data["data"]["user"]

    raise RuntimeError("Could not fetch GitHub stats from API, gh CLI, or cache.")


def summarize_calendar(user: dict[str, Any]) -> dict[str, Any]:
    cal = user["contributionsCollection"]["contributionCalendar"]
    weeks = cal["weeks"]
    days: list[dict[str, Any]] = [d for w in weeks for d in w["contributionDays"]]

    best_day = max(days, key=lambda d: d["contributionCount"]) if days else {"date": "", "contributionCount": 0}
    best_day_date = ""
    if best_day.get("date"):
        parsed = dt.date.fromisoformat(best_day["date"])
        best_day_date = f"{parsed.day} {MONTH_SHORT[parsed.month - 1]} {parsed.year}"

    monthly: dict[tuple[int, int], int] = {}
    for d in days:
        parsed = dt.date.fromisoformat(d["date"])
        key = (parsed.year, parsed.month)
        monthly[key] = monthly.get(key, 0) + d["contributionCount"]

    sorted_months = sorted(monthly.items())[-12:]
    best_month_key, best_month_val = max(
        sorted_months, key=lambda kv: kv[1], default=((dt.date.today().year, dt.date.today().month), 0)
    )
    best_month_label = f"{MONTH_SHORT[best_month_key[1] - 1]} {best_month_key[0]}"

    # Last 26 weeks (~6 months) for the daily heatmap
    recent_weeks = weeks[-26:]
    recent_total = sum(d["contributionCount"] for w in recent_weeks for d in w["contributionDays"])

    today = dt.date.today()
    return {
        "total": cal["totalContributions"],
        "commits": user["contributionsCollection"]["totalCommitContributions"],
        "prs": user["contributionsCollection"]["totalPullRequestContributions"],
        "followers": user["followers"]["totalCount"],
        "public_repos": user["repositories"]["totalCount"],
        "best_day_count": best_day["contributionCount"],
        "best_day_date": best_day_date,
        "best_month_count": best_month_val,
        "best_month_label": best_month_label,
        "months": sorted_months,
        "recent_weeks": recent_weeks,
        "recent_total": recent_total,
        "updated": f"{today.day} {MONTH_SHORT[today.month - 1]} {today.year}",
    }


def card_shell(width: int, height: int, theme: dict[str, str], inner: str, pattern_id: str = "dots") -> str:
    bg = theme["bg"]
    dot = theme["dot"]
    border = theme["border"]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">
  <defs>
    <pattern id="{pattern_id}" x="0" y="0" width="20" height="20" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1.05" fill="{dot}" />
    </pattern>
    <style>
      .sans {{ font-family: "Inter", "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, Helvetica, Arial, sans-serif; }}
      .mono {{ font-family: "JetBrains Mono", "SFMono-Regular", ui-monospace, Menlo, Monaco, Consolas, monospace; }}
    </style>
  </defs>
  <rect x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="18" fill="{bg}" stroke="{border}" stroke-width="1.5" />
  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="17" fill="url(#{pattern_id})" />
  {inner}
</svg>
"""


def draw_hero(cfg: dict[str, Any]) -> str:
    t = cfg["theme"]
    w, h = 860, 240
    chips_svg = []
    cx = 40
    cy = 176
    for chip in cfg["chips"]:
        cw = max(112, len(chip) * 9 + 34)
        chips_svg.append(
            f'<rect x="{cx}" y="{cy}" width="{cw}" height="34" rx="17" fill="{t["card"]}" stroke="{t["border"]}" stroke-width="1.2" />'
            f'<circle cx="{cx + 16}" cy="{cy + 17}" r="3.5" fill="{t["accent"]}" />'
            f'<text x="{cx + 28}" y="{cy + 21.5}" class="mono" font-size="12.5" fill="{t["text"]}">{esc(chip)}</text>'
        )
        cx += cw + 12

    inner = f"""
  <rect x="40" y="34" width="128" height="24" rx="6" fill="{t['accent']}" />
  <text x="52" y="50.5" class="mono" font-size="11.5" font-weight="700" fill="{t['bg']}">@{esc(cfg['username'])} · OPEN</text>
  <text x="40" y="106" class="sans" font-size="44" font-weight="800" letter-spacing="-1.2" fill="{t['text']}">Hi, I'm <tspan fill="{t['accent']}">{esc(cfg['name'])}.</tspan></text>
  <text x="40" y="140" class="sans" font-size="17" font-weight="500" fill="{t['muted']}">{esc(cfg['role'])}</text>
  <text x="40" y="162" class="mono" font-size="12.5" fill="{t['dim']}">{esc(cfg['tagline'])}</text>
  {''.join(chips_svg)}
  <g transform="translate(720, 48)">
    <rect x="0" y="0" width="98" height="98" rx="16" fill="{t['card']}" stroke="{t['accent']}" stroke-width="1.5" stroke-opacity="0.55" />
    <text x="49" y="58" text-anchor="middle" class="mono" font-size="30" font-weight="800" fill="{t['accent']}">&lt;/&gt;</text>
    <text x="49" y="80" text-anchor="middle" class="mono" font-size="10.5" fill="{t['muted']}">DHAKA · BD</text>
  </g>
"""
    return card_shell(w, h, t, inner, "dots-hero")


def draw_button(label: str, sub: str, theme: dict[str, str], pid: str, highlight: bool = False) -> str:
    w, h = 205, 68
    border = theme["accent"] if highlight else theme["border"]
    title_color = theme["accent"] if highlight else theme["text"]
    inner = f"""
  <rect x="1.5" y="1.5" width="{w - 3}" height="{h - 3}" rx="17" fill="none" stroke="{border}" stroke-opacity="{'0.65' if highlight else '0.35'}" stroke-width="1" />
  <circle cx="24" cy="34" r="5" fill="{theme['accent']}" />
  <text x="40" y="31" class="sans" font-size="16" font-weight="700" fill="{title_color}">{esc(label)}</text>
  <text x="40" y="49" class="mono" font-size="11.5" fill="{theme['muted']}">{esc(sub)}</text>
  <text x="{w - 22}" y="39" text-anchor="end" class="mono" font-size="16" fill="{theme['accent']}">→</text>
"""
    return card_shell(w, h, theme, inner, pid)


def draw_stats(cfg: dict[str, Any], s: dict[str, Any]) -> str:
    t = cfg["theme"]
    w, h = 860, 152
    cols = [
        ("CONTRIBUTIONS (1Y)", f"{s['total']:,}", f"{s['commits']:,} commits · {s['prs']} PRs"),
        ("BEST MONTH", f"{s['best_month_count']:,}", s["best_month_label"]),
        ("BEST SINGLE DAY", f"{s['best_day_count']:,}", s["best_day_date"] or "—"),
        ("PUBLIC REPOS", f"{s['public_repos']}", f"{s['followers']} followers"),
    ]
    cw = (w - 80) // 4
    items = []
    for idx, (label, val, sub) in enumerate(cols):
        x = 40 + idx * cw
        items.append(
            f'<text x="{x}" y="66" class="mono" font-size="11" letter-spacing="0.8" fill="{t["dim"]}">{esc(label)}</text>'
            f'<text x="{x}" y="108" class="sans" font-size="36" font-weight="800" fill="{t["accent"] if idx == 0 else t["text"]}">{esc(val)}</text>'
            f'<text x="{x}" y="130" class="mono" font-size="11.5" fill="{t["muted"]}">{esc(sub)}</text>'
        )
        if idx > 0:
            items.append(f'<line x1="{x - 16}" y1="54" x2="{x - 16}" y2="128" stroke="{t["border"]}" stroke-width="1" />')

    inner = f"""
  <text x="40" y="34" class="mono" font-size="11.5" fill="{t['muted']}">GITHUB STATS · LIVE</text>
  <text x="{w - 40}" y="34" text-anchor="end" class="mono" font-size="11" fill="{t['dim']}">redrawn {esc(s['updated'])}</text>
  {''.join(items)}
"""
    return card_shell(w, h, t, inner, "dots-stats")


def draw_heatmap(cfg: dict[str, Any], s: dict[str, Any]) -> str:
    t = cfg["theme"]
    w, h = 420, 210
    weeks = s["recent_weeks"]
    max_c = max((d["contributionCount"] for wk in weeks for d in wk["contributionDays"]), default=1) or 1

    cell = 11
    gap = 3
    start_x = 24
    start_y = 66
    rects = []
    for wi, wk in enumerate(weeks):
        for di, d in enumerate(wk["contributionDays"]):
            c = d["contributionCount"]
            if c == 0:
                fill = "#1b1b22"
            elif c / max_c < 0.25:
                fill = t["accent_dim"]
            elif c / max_c < 0.55:
                fill = t["accent_mid"]
            elif c / max_c < 0.85:
                fill = t["accent_soft"]
            else:
                fill = t["accent"]
            rx = start_x + wi * (cell + gap)
            ry = start_y + di * (cell + gap)
            rects.append(
                f'<rect x="{rx}" y="{ry}" width="{cell}" height="{cell}" rx="2.5" fill="{fill}">'
                f'<title>{esc(d["date"])}: {c} contributions</title></rect>'
            )

    legend_colors = ["#1b1b22", t["accent_dim"], t["accent_mid"], t["accent_soft"], t["accent"]]
    legend = ['<text x="292" y="185" class="mono" font-size="10" fill="' + t["dim"] + '">less</text>']
    for i, col in enumerate(legend_colors):
        legend.append(f'<rect x="{322 + i * 14}" y="176" width="10" height="10" rx="2" fill="{col}" />')
    legend.append(f'<text x="394" y="185" class="mono" font-size="10" fill="{t["dim"]}">more</text>')

    inner = f"""
  <text x="24" y="34" class="sans" font-size="16" font-weight="700" fill="{t['text']}">Daily Heatmap</text>
  <text x="24" y="52" class="mono" font-size="11" fill="{t['muted']}">{s['recent_total']:,} contributions in the last 6 months</text>
  {''.join(rects)}
  {''.join(legend)}
"""
    return card_shell(w, h, t, inner, "dots-heat")


def draw_months(cfg: dict[str, Any], s: dict[str, Any]) -> str:
    t = cfg["theme"]
    w, h = 420, 210
    months = s["months"]
    max_v = max((v for _, v in months), default=1) or 1
    min_v = min((v for _, v in months), default=0)

    bar_w = 22
    gap = 9
    base_y = 166
    max_h = 86
    start_x = 26
    bars = []
    for i, ((yr, mo), val) in enumerate(months):
        bh = max(4, int((val / max_v) * max_h)) if val > 0 else 3
        bx = start_x + i * (bar_w + gap)
        by = base_y - bh
        is_peak = val == max_v and val > 0
        fill = t["accent"] if is_peak else ("#3f3f4a" if val > 0 else "#1c1c23")
        bars.append(f'<rect x="{bx}" y="{by}" width="{bar_w}" height="{bh}" rx="4" fill="{fill}" />')
        if is_peak:
            bars.append(f'<text x="{bx + bar_w / 2}" y="{by - 6}" text-anchor="middle" class="mono" font-size="10" font-weight="700" fill="{t["accent"]}">{val}</text>')
        bars.append(f'<text x="{bx + bar_w / 2}" y="184" text-anchor="middle" class="mono" font-size="9.5" fill="{t["dim"]}">{MONTH_SHORT[mo - 1][0]}</text>')

    inner = f"""
  <text x="24" y="34" class="sans" font-size="16" font-weight="700" fill="{t['text']}">Monthly Activity</text>
  <text x="24" y="52" class="mono" font-size="11" fill="{t['muted']}">last 12 months · range {min_v} to {max_v}</text>
  <line x1="22" y1="{base_y}" x2="{w - 22}" y2="{base_y}" stroke="{t['border']}" stroke-width="1" />
  {''.join(bars)}
"""
    return card_shell(w, h, t, inner, "dots-months")


def draw_terminal(cfg: dict[str, Any]) -> str:
    t = cfg["theme"]
    w, h = 860, 212
    rows = []
    y = 84
    for entry in cfg["terminal"]:
        rows.append(
            f'<text x="36" y="{y}" class="mono" font-size="13" fill="{t["accent"]}">{esc(entry["label"]):}</text>'
            f'<text x="148" y="{y}" class="mono" font-size="13" fill="{t["dim"]}">:</text>'
            f'<text x="168" y="{y}" class="mono" font-size="13" fill="{t["text"]}">{esc(entry["value"])}</text>'
        )
        y += 26

    inner = f"""
  <circle cx="36" cy="30" r="5" fill="#ff5f56" />
  <circle cx="54" cy="30" r="5" fill="#ffbd2e" />
  <circle cx="72" cy="30" r="5" fill="#27c93f" />
  <text x="96" y="34" class="mono" font-size="12" fill="{t['muted']}">{esc(cfg['username'])}@github:~$</text>
  <text x="218" y="34" class="mono" font-size="12" font-weight="700" fill="{t['accent']}">whoami</text>
  <line x1="24" y1="48" x2="{w - 24}" y2="48" stroke="{t['border']}" stroke-width="1" />
  {''.join(rows)}
"""
    return card_shell(w, h, t, inner, "dots-term")


def main() -> None:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    user = fetch_github_stats(cfg["username"])
    summary = summarize_calendar(user)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    files = {
        "hero.svg": draw_hero(cfg),
        "btn-linkedin.svg": draw_button("LinkedIn", "in/xrf4t", cfg["theme"], "dots-li", highlight=True),
        "btn-x.svg": draw_button("X / Twitter", "@xrf4t", cfg["theme"], "dots-x"),
        "btn-email.svg": draw_button("Email", "say hello", cfg["theme"], "dots-em"),
        "btn-portfolio.svg": draw_button("Portfolio", "view work", cfg["theme"], "dots-pf"),
        "stats.svg": draw_stats(cfg, summary),
        "heatmap.svg": draw_heatmap(cfg, summary),
        "months.svg": draw_months(cfg, summary),
        "terminal.svg": draw_terminal(cfg),
    }

    for name, content in files.items():
        (OUT_DIR / name).write_text(content, encoding="utf-8")
        print(f"wrote img/{name} ({len(content):,} bytes)")

    print(
        f"Summary: total={summary['total']}, commits={summary['commits']}, "
        f"best_month={summary['best_month_count']} ({summary['best_month_label']}), "
        f"best_day={summary['best_day_count']} ({summary['best_day_date']})"
    )


if __name__ == "__main__":
    main()
