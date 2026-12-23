# Gil's Arena Fantasy League Tracker (2026–27)

**Live Tracker:** https://nero1006.github.io/gils-arena-fantasy/

An unofficial, non-commercial web tracker for the 2026–27 *Gil's Arena* NBA Fantasy Draft, built to display automated standings, Top-5 best-ball cutoffs, individual player box-score totals, and season-long score/rank trends across desktop and mobile browsers.

## League Rules & Scoring

- **Format:** 8 managers, 8 players per roster (64 total picks, snake draft).
- **Best-Ball Cutoff:** Only each manager's **top 5** highest-scoring players count toward the team total; the remaining 3 players sit on the bench.
- **Winner:** Highest combined Top-5 total at the end of the 2026–27 NBA regular season.
- **Scoring System (ESPN Default):**

| Stat | Points |
| :--- | :---: |
| Point (`PTS`) | `+1` |
| 3-Pointer Made (`3PM`) | `+1` |
| Field Goal Attempt (`FGA`) | `-1` |
| Field Goal Made (`FGM`) | `+2` |
| Free Throw Attempt (`FTA`) | `-1` |
| Free Throw Made (`FTM`) | `+1` |
| Rebound (`REB`) | `+1` |
| Assist (`AST`) | `+2` |
| Steal (`STL`) | `+4` |
| Block (`BLK`) | `+4` |
| Turnover (`TOV`) | `-2` |

## How It Works

1. **`rosters.json`** stores the static draft board (8 managers, 64 picks, and name aliases).
2. **`update_stats.py`** (Python standard library only, zero external dependencies) fetches current NBA rosters and 2026–27 regular-season player totals from publicly accessible ESPN JSON endpoints, computes fantasy points and Top-5 vs. bench splits, and writes **`data.json`** plus daily snapshots to **`history.json`**.
3. **`.github/workflows/update.yml`** runs `update_stats.py` automatically 4× daily (`02:15`, `08:15`, `14:15`, and `20:15` UTC) via GitHub Actions, commits updated JSON files back to `main`, and deploys the static bundle (`index.html`, `data.json`, `history.json`) to GitHub Pages.
4. **`index.html`** renders the mobile-responsive dashboard directly from those precomputed JSON files—fast page loads with no backend server, no API keys, and no client-side CORS issues.

## Disclaimer & Attribution

- **Non-Affiliation:** This is an independent, non-commercial personal project created strictly for informational and recreational tracking. It is **not** affiliated with, endorsed by, sponsored by, or officially connected to *Gil's Arena*, Playmaker, Polymarket, the NBA, or ESPN.
- **Trademarks & Data:** All league names, team names, player names, headshots, and game statistics remain the property of their respective rights holders (NBA, ESPN, and media partners) and are retrieved solely for non-commercial display.
- **No Warranty:** Calculations and automated updates are provided **"as is"** on a best-effort basis without warranty of any kind. Stats may lag behind live box scores or differ slightly from official tallies if upstream data schemas change.

## License

The source code in this repository is licensed under the [MIT License](LICENSE).
