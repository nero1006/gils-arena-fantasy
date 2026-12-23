import concurrent.futures
import datetime as dt
import json
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent
ROSTERS_FILE = ROOT / "rosters.json"
DATA_FILE = ROOT / "data.json"
HISTORY_FILE = ROOT / "history.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "application/json",
}

TEAMS_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams?limit=40"
ROSTER_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{team_id}/roster"
STATS_URL = "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{athlete_id}/stats?seasontype=2"
CORE_STATS_URL = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/seasons/{year}/types/2/athletes/{athlete_id}/statistics"
SEARCH_URL = "https://site.web.api.espn.com/apis/common/v3/search?query={q}&limit=5&type=player&sport=basketball&league=nba"


def fetch_json(url: str, retries: int = 3, timeout: int = 20):
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            last_err = exc
            time.sleep(0.6 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch {url}: {last_err}")


def norm_name(name: str) -> str:
    text = unicodedata.normalize("NFKD", name or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def strip_suffix(normalized: str) -> str:
    return re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", normalized).strip()


def parse_int(val) -> int:
    if val is None:
        return 0
    s = str(val).strip().replace(",", "")
    if not s or s in ("--", "-", "N/A"):
        return 0
    try:
        return int(round(float(s)))
    except ValueError:
        return 0


def parse_made_att(val) -> tuple[int, int]:
    if not val or "-" not in str(val):
        return 0, 0
    parts = str(val).split("-", 1)
    return parse_int(parts[0]), parse_int(parts[1])


def zero_stats() -> dict:
    return {
        "gp": 0,
        "pts": 0,
        "tpm": 0,
        "fgm": 0,
        "fga": 0,
        "ftm": 0,
        "fta": 0,
        "reb": 0,
        "ast": 0,
        "stl": 0,
        "blk": 0,
        "tov": 0,
    }


def calc_fpts(s: dict) -> int:
    return (
        s["pts"]
        + s["tpm"]
        - s["fga"]
        + (2 * s["fgm"])
        - s["fta"]
        + s["ftm"]
        + s["reb"]
        + (2 * s["ast"])
        + (4 * s["stl"])
        + (4 * s["blk"])
        - (2 * s["tov"])
    )


def build_roster_index() -> tuple[dict, dict]:
    teams_data = fetch_json(TEAMS_URL)
    leagues = teams_data.get("sports", [{}])[0].get("leagues", [{}])
    team_entries = leagues[0].get("teams", []) if leagues else []

    teams = []
    for entry in team_entries:
        t = entry.get("team", entry)
        if t.get("id"):
            teams.append((str(t["id"]), t.get("abbreviation", "")))

    exact_map = {}
    base_map = {}

    def load_team(team_info):
        tid, abbr = team_info
        payload = fetch_json(ROSTER_URL.format(team_id=tid))
        athletes = payload.get("athletes", [])
        flat = []
        for item in athletes:
            if isinstance(item, dict) and "items" in item:
                flat.extend(item["items"])
            elif isinstance(item, dict):
                flat.append(item)
        return abbr, flat

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        for abbr, athletes in pool.map(load_team, teams):
            for a in athletes:
                aid = str(a.get("id", "")).strip()
                display = a.get("displayName") or a.get("fullName") or ""
                if not aid or not display:
                    continue
                injuries = a.get("injuries") or []
                injury_status = injuries[0].get("status", "") if injuries else ""
                record = {
                    "espn_id": aid,
                    "espn_name": display,
                    "team": abbr,
                    "pos": (a.get("position") or {}).get("abbreviation", ""),
                    "headshot": (a.get("headshot") or {}).get("href", ""),
                    "injury": injury_status,
                }
                for candidate in {display, a.get("fullName") or ""}:
                    n = norm_name(candidate)
                    if n:
                        exact_map[n] = record
                        base_map.setdefault(strip_suffix(n), record)

    return exact_map, base_map


def search_espn_player(name: str):
    q = urllib.parse.quote(name)
    try:
        payload = fetch_json(SEARCH_URL.format(q=q))
    except Exception:
        return None
    target = strip_suffix(norm_name(name))
    for item in payload.get("items", []):
        if item.get("type") != "player":
            continue
        display = item.get("displayName", "")
        if strip_suffix(norm_name(display)) == target and item.get("id"):
            return {
                "espn_id": str(item["id"]),
                "espn_name": display,
                "team": item.get("teamRelationships", [{}])[0].get("core", {}).get("abbreviation", "")
                if item.get("teamRelationships")
                else "",
                "pos": "",
                "headshot": (item.get("image") or {}).get("default", ""),
                "injury": "",
            }
    return None


def resolve_player(entry: dict, exact_map: dict, base_map: dict):
    candidates = [entry["name"]] + entry.get("aliases", [])
    for c in candidates:
        n = norm_name(c)
        if n in exact_map:
            return exact_map[n]
    for c in candidates:
        b = strip_suffix(norm_name(c))
        if b in base_map:
            return base_map[b]
    return search_espn_player(entry["name"])


def extract_stats_from_row(names: list[str], values: list) -> dict:
    row = dict(zip(names, values))
    s = zero_stats()
    s["gp"] = parse_int(row.get("gamesPlayed"))
    s["pts"] = parse_int(row.get("points"))

    if "fieldGoalsMade-fieldGoalsAttempted" in row:
        s["fgm"], s["fga"] = parse_made_att(row.get("fieldGoalsMade-fieldGoalsAttempted"))
    else:
        s["fgm"] = parse_int(row.get("fieldGoalsMade"))
        s["fga"] = parse_int(row.get("fieldGoalsAttempted"))

    if "threePointFieldGoalsMade-threePointFieldGoalsAttempted" in row:
        s["tpm"], _ = parse_made_att(
            row.get("threePointFieldGoalsMade-threePointFieldGoalsAttempted")
        )
    else:
        s["tpm"] = parse_int(row.get("threePointFieldGoalsMade"))

    if "freeThrowsMade-freeThrowsAttempted" in row:
        s["ftm"], s["fta"] = parse_made_att(row.get("freeThrowsMade-freeThrowsAttempted"))
    else:
        s["ftm"] = parse_int(row.get("freeThrowsMade"))
        s["fta"] = parse_int(row.get("freeThrowsAttempted"))

    s["reb"] = parse_int(row.get("totalRebounds") or row.get("rebounds"))
    s["ast"] = parse_int(row.get("assists"))
    s["stl"] = parse_int(row.get("steals"))
    s["blk"] = parse_int(row.get("blocks"))
    s["tov"] = parse_int(row.get("turnovers"))
    return s


def fetch_core_stats_fallback(espn_id: str, season_year: int) -> dict:
    try:
        payload = fetch_json(CORE_STATS_URL.format(year=season_year, athlete_id=espn_id))
    except Exception:
        return zero_stats()

    flat = {}
    for cat in payload.get("splits", {}).get("categories", []):
        for st in cat.get("stats", []):
            name = st.get("name")
            if name and "value" in st:
                flat[name] = st["value"]

    if not flat:
        return zero_stats()

    s = zero_stats()
    s["gp"] = parse_int(flat.get("gamesPlayed"))
    s["pts"] = parse_int(flat.get("points"))
    s["fgm"] = parse_int(flat.get("fieldGoalsMade"))
    s["fga"] = parse_int(flat.get("fieldGoalsAttempted"))
    s["tpm"] = parse_int(flat.get("threePointFieldGoalsMade"))
    s["ftm"] = parse_int(flat.get("freeThrowsMade"))
    s["fta"] = parse_int(flat.get("freeThrowsAttempted"))
    s["reb"] = parse_int(flat.get("rebounds") or flat.get("totalRebounds"))
    s["ast"] = parse_int(flat.get("assists"))
    s["stl"] = parse_int(flat.get("steals"))
    s["blk"] = parse_int(flat.get("blocks"))
    s["tov"] = parse_int(flat.get("turnovers"))
    return s


def select_season_rows(cat: dict, season_year: int, season_label: str) -> list[dict]:
    rows = []
    for entry in cat.get("statistics", []):
        season_info = entry.get("season", {})
        if (
            season_info.get("year") == season_year
            or season_info.get("displayName") == season_label
        ):
            rows.append(entry)
    if not rows:
        return []

    combined = [
        r for r in rows
        if r.get("teamId") is None or str(r.get("teamSlug", "")).lower() in ("tot", "total")
    ]
    if combined:
        return [combined[0]]

    deduped = []
    seen_teams = set()
    for r in rows:
        tid = r.get("teamId")
        if tid is not None and tid in seen_teams:
            continue
        if tid is not None:
            seen_teams.add(tid)
        deduped.append(r)
    return deduped


def extract_gp_from_cat(cat: dict, season_year: int, season_label: str) -> int:
    if not cat:
        return 0
    names = cat.get("names", [])
    labels = cat.get("labels", [])
    gp_idx = None
    if "gamesPlayed" in names:
        gp_idx = names.index("gamesPlayed")
    elif "GP" in labels:
        gp_idx = labels.index("GP")
    if gp_idx is None:
        return 0

    total_gp = 0
    for r in select_season_rows(cat, season_year, season_label):
        vals = r.get("stats", [])
        if gp_idx < len(vals):
            total_gp += parse_int(vals[gp_idx])
    return total_gp


def fetch_player_totals(espn_id: str, season_year: int, season_label: str) -> dict:
    try:
        payload = fetch_json(STATS_URL.format(athlete_id=espn_id))
    except Exception:
        return fetch_core_stats_fallback(espn_id, season_year)

    categories = payload.get("categories", [])
    totals_cat = next((c for c in categories if c.get("name") == "totals"), None)
    avg_cat = next((c for c in categories if c.get("name") == "averages"), None)

    if not totals_cat:
        return fetch_core_stats_fallback(espn_id, season_year)

    names = totals_cat.get("names", [])
    rows = select_season_rows(totals_cat, season_year, season_label)
    if not rows:
        return zero_stats()

    agg = zero_stats()
    for r in rows:
        part = extract_stats_from_row(names, r.get("stats", []))
        for k in agg:
            agg[k] += part[k]

    if agg["gp"] == 0:
        agg["gp"] = extract_gp_from_cat(avg_cat, season_year, season_label)

    if agg["gp"] == 0:
        for cat in categories:
            gp = extract_gp_from_cat(cat, season_year, season_label)
            if gp > 0:
                agg["gp"] = gp
                break

    if agg["gp"] == 0 and any(agg[k] > 0 for k in ("pts", "fga", "reb", "ast")):
        agg["gp"] = fetch_core_stats_fallback(espn_id, season_year)["gp"]

    return agg


def update_history(now_utc: dt.datetime, teams_out: list[dict]):
    today = now_utc.strftime("%Y-%m-%d")
    if HISTORY_FILE.exists():
        history = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    else:
        history = {"snapshots": []}

    snapshot = {
        "date": today,
        "updated_at": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scores": {t["manager"]: t["total_fpts"] for t in teams_out},
        "ranks": {t["manager"]: t["rank"] for t in teams_out},
    }

    snapshots = [s for s in history.get("snapshots", []) if s.get("date") != today]
    snapshots.append(snapshot)
    snapshots.sort(key=lambda s: s["date"])
    history["snapshots"] = snapshots

    HISTORY_FILE.write_text(json.dumps(history, indent=2) + "\n", encoding="utf-8")


def main():
    config = json.loads(ROSTERS_FILE.read_text(encoding="utf-8"))
    season_label = config["season"]
    season_year = config["espn_season_year"]
    top_n = config.get("top_n_count", 5)

    print("Building NBA roster index from ESPN...")
    exact_map, base_map = build_roster_index()
    print(f"Indexed {len(exact_map)} roster name entries.")

    all_slots = []
    unmatched = []
    for team in config["teams"]:
        for p in team["players"]:
            info = resolve_player(p, exact_map, base_map)
            if not info:
                unmatched.append(p["name"])
            all_slots.append((team["manager"], p, info))

    def fetch_slot(slot):
        manager, p, info = slot
        if not info:
            stats = zero_stats()
        else:
            stats = fetch_player_totals(info["espn_id"], season_year, season_label)
        fpts = calc_fpts(stats)
        gp = stats["gp"]
        return {
            "manager": manager,
            "pick": p["pick"],
            "name": p["name"],
            "espn_id": info["espn_id"] if info else None,
            "team": info["team"] if info else "",
            "pos": info["pos"] if info else "",
            "headshot": info["headshot"] if info else "",
            "injury": info["injury"] if info else "",
            "gp": gp,
            "fpts": fpts,
            "fppg": round(fpts / gp, 2) if gp > 0 else 0.0,
            "stats": stats,
        }

    print(f"Fetching {season_label} stats for {len(all_slots)} drafted players...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(fetch_slot, all_slots))

    by_manager = {t["manager"]: [] for t in config["teams"]}
    for item in results:
        by_manager[item.pop("manager")].append(item)

    teams_out = []
    for t in config["teams"]:
        manager = t["manager"]
        players = by_manager[manager]
        players.sort(key=lambda x: (-x["fpts"], x["pick"]))
        for idx, p in enumerate(players, start=1):
            p["rank_on_team"] = idx
            p["counting"] = idx <= top_n

        total_fpts = sum(p["fpts"] for p in players[:top_n])
        bench_fpts = sum(p["fpts"] for p in players[top_n:])
        cutoff_gap = (
            players[top_n - 1]["fpts"] - players[top_n]["fpts"]
            if len(players) > top_n
            else 0
        )

        teams_out.append(
            {
                "manager": manager,
                "total_fpts": total_fpts,
                "bench_fpts": bench_fpts,
                "all_8_fpts": total_fpts + bench_fpts,
                "cutoff_gap": cutoff_gap,
                "players": players,
            }
        )

    teams_out.sort(key=lambda x: (-x["total_fpts"], -x["all_8_fpts"], x["manager"]))
    leader_pts = teams_out[0]["total_fpts"] if teams_out else 0
    for rank, team in enumerate(teams_out, start=1):
        team["rank"] = rank
        team["behind_leader"] = leader_pts - team["total_fpts"]

    now_utc = dt.datetime.now(dt.timezone.utc)
    output = {
        "league": "Gil's Arena Fantasy League",
        "season": season_label,
        "top_n_count": top_n,
        "updated_at": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scoring": {
            "PTS": 1,
            "3PM": 1,
            "FGA": -1,
            "FGM": 2,
            "FTA": -1,
            "FTM": 1,
            "REB": 1,
            "AST": 2,
            "STL": 4,
            "BLK": 4,
            "TOV": -2,
        },
        "unmatched": unmatched,
        "teams": teams_out,
    }

    DATA_FILE.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    update_history(now_utc, teams_out)

    print("\n=== STANDINGS ===")
    for t in teams_out:
        print(f"#{t['rank']} {t['manager']:18s} | Top 5: {t['total_fpts']:5d} | Bench: {t['bench_fpts']:5d}")
    if unmatched:
        print(f"\nWARNING - Unmatched players ({len(unmatched)}): {', '.join(unmatched)}")
    else:
        print("\nAll 64 players matched cleanly!")


if __name__ == "__main__":
    main()
