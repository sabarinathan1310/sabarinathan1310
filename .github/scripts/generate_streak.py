import datetime
import json
import os
import re
import sys
import urllib.request


def fetch_via_graphql(username: str, token: str):
    """Fetch full contribution calendar for the past year via GitHub GraphQL API."""
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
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
    """
    payload = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "streak-svg-generator",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    days = []
    for w in cal["weeks"]:
        for d in w["contributionDays"]:
            days.append((d["date"], int(d["contributionCount"])))
    return cal["totalContributions"], days


def fetch_via_html(username: str, html_path: str | None = None):
    """Fallback: parse public GitHub contributions HTML."""
    if html_path and os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            html_text = f.read()
    else:
        url = f"https://github.com/users/{username}/contributions"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            html_text = resp.read().decode("utf-8")

    # Match total contributions header e.g. "95 contributions in the last year"
    m_total = re.search(r"([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year", html_text)
    total = int(m_total.group(1).replace(",", "")) if m_total else 0

    # Match each day cell and its tooltip count
    # GitHub renders data-date="YYYY-MM-DD" id="contribution-day-component-..." and <tool-tip for="...">N contributions on ...</tool-tip>
    day_ids = dict(
        re.findall(
            r'id="(contribution-day-component-[^"]+)"[^>]*data-date="(\d{4}-\d{2}-\d{2})"',
            html_text,
        )
    )
    # Also handle attribute order data-date before id
    for d, cid in re.findall(
        r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*id="(contribution-day-component-[^"]+)"',
        html_text,
    ):
        day_ids[cid] = d

    counts = {}
    for cid, tip in re.findall(
        r'<tool-tip[^>]*for="(contribution-day-component-[^"]+)"[^>]*>(.*?)</tool-tip>',
        html_text,
        re.S,
    ):
        if cid in day_ids:
            if "No contributions" in tip:
                c = 0
            else:
                mc = re.search(r"(\d+)\s+contribution", tip)
                c = int(mc.group(1)) if mc else 0
            counts[day_ids[cid]] = c

    days = sorted(counts.items(), key=lambda x: x[0])
    if total == 0 and days:
        total = sum(c for _, c in days)
    return total, days


def fmt_date(date_str: str) -> str:
    dt = datetime.date.fromisoformat(date_str)
    return dt.strftime("%b %d, %Y").replace(" 0", " ")


def fmt_short(date_str: str) -> str:
    dt = datetime.date.fromisoformat(date_str)
    return dt.strftime("%b %d").replace(" 0", " ")


def compute_streaks(days):
    if not days:
        return 0, "N/A", 0, "N/A"

    # Longest streak
    longest = 0
    longest_start = longest_end = days[0][0]
    cur = 0
    cur_start = days[0][0]
    for d, c in days:
        if c > 0:
            if cur == 0:
                cur_start = d
            cur += 1
            if cur > longest:
                longest = cur
                longest_start = cur_start
                longest_end = d
        else:
            cur = 0

    longest_range = (
        f"{fmt_short(longest_start)} - {fmt_short(longest_end)}"
        if longest > 0
        else "No streak yet"
    )

    # Current streak (walk backwards from latest day; allow today to be 0 if yesterday > 0)
    idx = len(days) - 1
    if idx >= 0 and days[idx][1] == 0:
        idx -= 1
    current = 0
    current_start = days[-1][0]
    current_end = days[-1][0]
    while idx >= 0 and days[idx][1] > 0:
        if current == 0:
            current_end = days[idx][0]
        current_start = days[idx][0]
        current += 1
        idx -= 1

    current_label = (
        f"{fmt_short(current_start)} - {fmt_short(current_end)}"
        if current > 1
        else (fmt_short(current_end) if current == 1 else fmt_short(days[-1][0]))
    )
    return current, current_label, longest, longest_range


def render_svg(total: int, total_range: str, current: int, current_label: str, longest: int, longest_range: str) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="495" height="195" viewBox="0 0 495 195" fill="none">
  <rect x="0.5" y="0.5" width="494" height="194" rx="8" fill="#0a0a0a" stroke="#D4AF37" stroke-width="1"/>

  <!-- Dividers -->
  <line x1="165" y1="30" x2="165" y2="165" stroke="#2a2412" stroke-width="1.5"/>
  <line x1="330" y1="30" x2="330" y2="165" stroke="#2a2412" stroke-width="1.5"/>

  <!-- Left: Total Contributions -->
  <text x="82.5" y="84" text-anchor="middle" fill="#FFFFFF" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="28" font-weight="700">{total}</text>
  <text x="82.5" y="114" text-anchor="middle" fill="#D4AF37" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="13.5" font-weight="600">Total Contributions</text>
  <text x="82.5" y="138" text-anchor="middle" fill="#9CA3AF" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="11.5">{total_range}</text>

  <!-- Center: Current Streak Ring + Flame -->
  <circle cx="247.5" cy="70" r="34" fill="none" stroke="#D4AF37" stroke-width="4.5"/>
  <circle cx="247.5" cy="36" r="10" fill="#0a0a0a"/>
  <path d="M247.5 26 C249.5 30 253 32 253 36.5 C253 39.8 250.5 42 247.5 42 C244.5 42 242 39.8 242 36.5 C242 34 243.5 31.5 245 30 C245 32 246.2 33 247 33 C246.2 30.5 246.5 28 247.5 26 Z" fill="#D4AF37"/>
  <text x="247.5" y="79" text-anchor="middle" fill="#FFFFFF" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="28" font-weight="700">{current}</text>
  <text x="247.5" y="128" text-anchor="middle" fill="#D4AF37" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="14" font-weight="700">Current Streak</text>
  <text x="247.5" y="150" text-anchor="middle" fill="#9CA3AF" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="11.5">{current_label}</text>

  <!-- Right: Longest Streak -->
  <text x="412.5" y="84" text-anchor="middle" fill="#FFFFFF" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="28" font-weight="700">{longest}</text>
  <text x="412.5" y="114" text-anchor="middle" fill="#D4AF37" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="13.5" font-weight="600">Longest Streak</text>
  <text x="412.5" y="138" text-anchor="middle" fill="#9CA3AF" font-family="Segoe UI, Inter, Arial, sans-serif" font-size="11.5">{longest_range}</text>
</svg>
"""


def main():
    username = os.environ.get("GITHUB_USER", "sabarinathan1310")
    token = os.environ.get("GITHUB_TOKEN")
    html_path = sys.argv[1] if len(sys.argv) > 1 else None
    out_path = os.environ.get("STREAK_OUT", r"assets\streak.svg")

    if token:
        total, days = fetch_via_graphql(username, token)
    else:
        total, days = fetch_via_html(username, html_path)

    current, current_label, longest, longest_range = compute_streaks(days)
    start_date = fmt_date(days[0][0]) if days else "Present"
    total_range = f"{start_date} - Present"

    svg = render_svg(total, total_range, current, current_label, longest, longest_range)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Wrote {out_path}: total={total}, current={current}, longest={longest}")


if __name__ == "__main__":
    main()
