"""Builds fresh set 2 (written 11 Dec by Claude, same author as the tool, BEFORE the round-2 fixes; labels from tools/probe.py)."""
import json, os
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, "..", "..", "pandas_polars_outside")
def src(case): return open(os.path.join(OUT, "cases", case, "before.py")).read()
CD_SCHEMA = 'SCHEMA = {"team_id": "int", "team_name": "str", "PTS": "int", "REB": "int"}\n'
WM_HEAD = 'SCHEMA = {"NORM_a": "float", "NORM_b": "float", "SEASON_GAMES": "int"}\nFIXWITNESS_ARGS = {"col_weights": {"a": 1.0, "b": -2.0}}\n'
def cd(): return open(os.path.join(OUT, "mutation", "JK1_delta", "before.py")).read().replace("on='team_id', how='left', suffixes", "on='team_id', suffixes") + "\n" + CD_SCHEMA
def wm():
    t = src("M16_weighted_metric"); a, b = t.split("def season_factor"); return a.replace("SEASON_FULL_GAMES = 20", "SEASON_FULL_GAMES = 20\n" + WM_HEAD) + "def season_factor" + b
M, C = "mutation", "control"
CASES = [
 ("H01", src("M10_drop_stale_players"), [("years=STALE_PLAYER_YEARS)", "years=STALE_PLAYER_YEARS - 1)")], M, "cutoff one year shorter", "drop_stale_players"),
 ("H02", src("M10_drop_stale_players"), [('transform("max")', 'transform("min")')], M, "newest -> oldest game", "drop_stale_players"),
 ("H03", src("M11_add_efficiency"), [("LEAGUE_FG_PCT = 0.471", "LEAGUE_FG_PCT = 0.5")], M, "constant", "add_efficiency"),
 ("H04", src("M11_add_efficiency"), [('("FTM", "FTA", LEAGUE_FT_PCT)', '("FTA", "FTM", LEAGUE_FT_PCT)')], M, "made/attempts swapped", "add_efficiency"),
 ("H05", src("M03_team_value"), [("df['team_id'] == team_id", "df['team_id'] != team_id")], M, "== to !=", "_team_value"),
 ("H06", src("M02_first_number"), [(".iloc[0]", ".iloc[-1]")], M, "first -> last", "_first_number"),
 ("H07", src("M02_first_number"), [("return math.nan", "return 0.0")], M, "missing column default", "_first_number"),
 ("H08", cd(), [("delta = end_df[id_cols + counting_cols].copy()", "delta = end_df[id_cols].copy()")], M, "no start: drop counting columns", "compute_delta"),
 ("H09", cd(), [("merged[f'{col}_end'] - merged[f'{col}_start']", "merged[f'{col}_start'] - merged[f'{col}_end']")], M, "delta reversed", "compute_delta"),
 ("H10", src("M08_append_dedup"), [("drop_duplicates(subset=keys, keep=\"last\")", "drop_duplicates(keep=\"last\")")], M, "dedupe on all columns", "_append_dedup"),
 ("H11", src("M14_season_factor"), [("clip(lower=0,", "clip(lower=1,")], M, "clip lower", "season_factor"),
 ("H12", wm(), [("sum(abs(w) for w in col_weights.values() if w)", "sum(w for w in col_weights.values() if w)")], M, "abs removed", "weighted_metric"),
 ("J01", src("M10_drop_stale_players"), [("pd.Timestamp(as_of)", "pd.to_datetime(as_of)")], C, "to_datetime", "drop_stale_players"),
 ("J02", src("M11_add_efficiency"), [("df[name] = df[made].astype(float) - p * df[att].astype(float)", "df = df.assign(**{name: df[made].astype(float) - p * df[att].astype(float)})")], C, "assign", "add_efficiency"),
 ("J03", src("M03_team_value"), [("if not rows.empty else None", "if len(rows) else None")], C, "len", "_team_value"),
 ("J04", src("M02_first_number"), [("value = pd.to_numeric(df[column], errors='coerce').iloc[0]", "value = pd.to_numeric(df[column], errors='coerce').to_numpy()[0]")], C, "to_numpy", "_first_number"),
 ("J05", cd(), [("end_df[id_cols + counting_cols].copy()", "end_df.loc[:, id_cols + counting_cols].copy()")], C, "loc", "compute_delta"),
 ("J06", src("M08_append_dedup"), [(".reset_index(drop=True)\n", ".reset_index(drop=True).copy()\n")], C, "copy", "_append_dedup"),
 ("J07", src("M14_season_factor"), [(".fillna(1.0)", ".where(lambda s: s.notna(), 1.0)")], C, "where", "season_factor"),
 ("J08", wm(), [("any_valid = any_valid | df[norm_col].notna()", "any_valid |= df[norm_col].notna()")], C, "in-place or", "weighted_metric"),
]
for cid, base, edits, kind, note, fn in CASES:
    after = base
    for old, new in edits:
        assert after.count(old) == 1, (cid, old, after.count(old)); after = after.replace(old, new)
    d = os.path.join(ROOT, "cases", cid); os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "before.py"), "w").write(base); open(os.path.join(d, "after.py"), "w").write(after)
    json.dump({"id": cid, "row": kind, "function": fn, "edit": note, "framework_before": "pandas", "framework_after": "pandas",
               "label_author": "us (Claude, same author as tool); label from tools/probe.py (plain pandas, independent of fixwitness)",
               "label": "TO_BE_SET_BY_PROBE"}, open(os.path.join(d, "meta.json"), "w"), indent=1)
print(len(CASES))
