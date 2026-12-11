"""Builds the fresh Step 2 set (written 11 Dec by Claude, same author as the tool; labels from tools/probe.py).
Base functions are the outside functions of benchmark/pandas_polars_outside (their pandas side). Each case = an edit."""
import json, os, re
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, "..", "..", "pandas_polars_outside")
def src(case): return open(os.path.join(OUT, "cases", case, "before.py")).read()

CD_SCHEMA = 'SCHEMA = {"team_id": "int", "team_name": "str", "PTS": "int", "REB": "int"}\n'
WM_HEAD = 'SCHEMA = {"NORM_a": "float", "NORM_b": "float", "SEASON_GAMES": "int"}\nFIXWITNESS_ARGS = {"col_weights": {"a": 1.0, "b": 2.0}}\n'
def cd():  # compute_delta lives in the tuned mutation set
    return open(os.path.join(OUT, "mutation", "JK1_delta", "before.py")).read().replace("on='team_id', how='left', suffixes", "on='team_id', suffixes") + "\n" + CD_SCHEMA
# (id, base text, [(old,new)], kind, note)
M, C = "mutation", "control"
CASES = [
 ("F01", src("M10_drop_stale_players"), [("players[last > cutoff]", "players[last >= cutoff]")], M, "boundary > to >="),
 ("F02", src("M10_drop_stale_players"), [(".reset_index(drop=True)", "")], M, "index reset removed"),
 ("F03", src("M11_add_efficiency"), [("- p * df[att]", "+ p * df[att]")], M, "sign flip"),
 ("F04", src("M14_season_factor"), [(".fillna(1.0)", ".fillna(0.0)")], M, "null default"),
 ("F05", src("M08_append_dedup"), [('keep="last"', 'keep="first"')], M, "keep last->first"),
 ("F06", src("M08_append_dedup"), [("subset=keys", "subset=keys[:1]")], M, "dedupe on first key only"),
 ("F07", src("M03_team_value"), [("rows.iloc[0]", "rows.iloc[-1]")], M, "first->last match"),
 ("F08", src("M03_team_value"), [("float(rows.iloc[0])", "float(rows.sum())")], M, "first->sum"),
 ("F09", src("M07_is_team_exists"), [("totals_df['team_id'].unique()", "totals_df['team_id'].head(1).unique()")], M, "only first row"),
 ("F10", src("M04_raw_stats"), [("if not pd.isna(row[c])", "if row[c] > 0")], M, "null filter -> positive filter"),
 ("F11", src("M16_weighted_metric").split("def season_factor")[0].replace("SEASON_FULL_GAMES = 20", "SEASON_FULL_GAMES = 20\n" + WM_HEAD) + "def season_factor" + src("M16_weighted_metric").split("def season_factor")[1], [(").where(any_valid)", ")")], M, "all-NaN rows stay NaN removed"),
 ("F12", cd(), [("merged[f'{col}_end'] - merged[f'{col}_start']", "merged[f'{col}_end'] + merged[f'{col}_start']")], M, "delta sign"),
 ("F13", cd(), [("end_df.merge(start_df[['team_id'] + shared], on='team_id',", "end_df.merge(start_df[['team_id'] + shared], on='team_id', how='outer',")], M, "inner->outer join"),
 ("F14", cd(), [("start_df is None or start_df.empty", "start_df is None")], M, "empty start no longer special"),
 ("G01", src("M10_drop_stale_players"), [("players[last > cutoff]", "players.loc[last.gt(cutoff)]")], C, "loc/gt"),
 ("G02", src("M11_add_efficiency"), [("df[made].astype(float) - p * df[att].astype(float)", "df[made].astype(float) - df[att].astype(float) * p")], C, "commuted product"),
 ("G03", src("M14_season_factor"), [("df[\"SEASON_GAMES\"].astype(float).clip(lower=0, upper=SEASON_FULL_GAMES) / SEASON_FULL_GAMES", "df[\"SEASON_GAMES\"].astype(float).clip(lower=0, upper=SEASON_FULL_GAMES).div(SEASON_FULL_GAMES)")], C, "div"),
 ("G04", src("M08_append_dedup"), [("pd.concat([base, new], ignore_index=True)", "pd.concat([base, new]).reset_index(drop=True)")], C, "reset after concat"),
 ("G05", src("M03_team_value"), [("not rows.empty", "len(rows) > 0")], C, "len check"),
 ("G06", src("M07_is_team_exists"), [("totals_df['team_id'].unique()", "set(totals_df['team_id'])")], C, "set membership"),
 ("G07", src("M04_raw_stats"), [("not pd.isna(row[c])", "pd.notna(row[c])")], C, "notna"),
 ("G08", cd(), [("delta['team_id'] = merged['team_id']", "delta['team_id'] = merged['team_id'].copy()")], C, "copy"),
 ("G09", src("M16_weighted_metric").split("def season_factor")[0].replace("SEASON_FULL_GAMES = 20", "SEASON_FULL_GAMES = 20\n" + WM_HEAD) + "def season_factor" + src("M16_weighted_metric").split("def season_factor")[1], [("acc = acc + df[norm_col].fillna(0.0) * weight", "acc = acc.add(df[norm_col].fillna(0.0) * weight)")], C, "add method"),
 ("G10", src("M11_add_efficiency"), [("df = df.copy()", "df = df.copy(deep=True)")], C, "deep copy"),
]
FUNC = {"F01": "drop_stale_players", "F02": "drop_stale_players", "F03": "add_efficiency", "F04": "season_factor", "F05": "_append_dedup", "F06": "_append_dedup",
        "F07": "_team_value", "F08": "_team_value", "F09": "is_team_exists", "F10": "_raw_stats", "F11": "weighted_metric", "F12": "compute_delta", "F13": "compute_delta", "F14": "compute_delta",
        "G01": "drop_stale_players", "G02": "add_efficiency", "G03": "season_factor", "G04": "_append_dedup", "G05": "_team_value", "G06": "is_team_exists", "G07": "_raw_stats", "G08": "compute_delta", "G09": "weighted_metric", "G10": "add_efficiency"}
for cid, base, edits, kind, note in CASES:
    after = base
    for old, new in edits:
        assert after.count(old) == 1, (cid, old, after.count(old))
        after = after.replace(old, new)
    d = os.path.join(ROOT, "cases", cid); os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "before.py"), "w").write(base); open(os.path.join(d, "after.py"), "w").write(after)
    json.dump({"id": cid, "row": kind, "function": FUNC[cid], "edit": note, "framework_before": "pandas", "framework_after": "pandas",
               "label_author": "us (Claude, same author as tool); label from tools/probe.py (plain pandas, independent of fixwitness)",
               "label": "TO_BE_SET_BY_PROBE"}, open(os.path.join(d, "meta.json"), "w"), indent=1)
print(len(CASES), "cases")
