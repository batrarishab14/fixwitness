H = "import pandas as pd\nimport numpy as np\n\n"
UG = "https://pandas.pydata.org/docs/user_guide/"
def T(i, source, request, schema, body):
    return dict(id="P_%02d" % i, source=source, request=request, schema=schema, old=H + body.strip("\n") + "\n")

TASKS = [
T(1, UG+"groupby.html#transformation (loop-over-groups pattern from SO https://stackoverflow.com/q/35640364)",
  "Use groupby.transform instead of looping over the groups.",
  {"grp": "str", "val": "float"},
"""
def f(df):
    out = df.copy()
    out['share'] = 0.0
    for k in df['grp'].unique():
        m = df['grp'] == k
        out.loc[m, 'share'] = df.loc[m, 'val'] / df.loc[m, 'val'].sum()
    return out
"""),
T(2, "https://stackoverflow.com/questions/16476924/how-can-i-iterate-over-rows-in-a-pandas-dataframe (iterrows anti-pattern)",
  "Remove the loop and make it vectorised.",
  {"price": "float", "qty": "int", "region": "str"},
"""
def f(df):
    totals = []
    for _, row in df.iterrows():
        t = row['price'] * row['qty']
        if row['region'] == 'EU':
            t = t * 1.2
        totals.append(t)
    out = df.copy()
    out['total'] = totals
    return out
"""),
T(3, "https://stackoverflow.com/questions/15705630/get-the-rows-which-have-the-max-value-in-groups-using-groupby",
  "Simplify this using drop_duplicates.",
  {"id": "int", "ts": "timestamp", "val": "float"},
"""
def f(df):
    return df.sort_values('ts').groupby('id').tail(1)
"""),
T(4, "https://stackoverflow.com/questions/19966018/pandas-filling-missing-values-by-mean-in-each-group",
  "Replace the apply with groupby.transform.",
  {"grp": "str", "x": "float"},
"""
def f(df):
    out = df.copy()
    out['x'] = out.groupby('grp', group_keys=False)['x'].apply(lambda s: s.fillna(s.mean()))
    return out
"""),
T(5, "https://stackoverflow.com/questions/26886653/create-new-column-based-on-values-from-other-columns-apply-a-function-of-multi",
  "Vectorise this with np.select instead of apply(axis=1).",
  {"score": "float", "age": "int"},
"""
def f(df):
    def label(r):
        if r['score'] >= 90:
            return 'A'
        elif r['score'] >= 70 and r['age'] < 30:
            return 'B'
        elif r['score'] >= 70:
            return 'C'
        return 'D'
    out = df.copy()
    out['label'] = out.apply(label, axis=1)
    return out
"""),
T(6, UG+"copy_on_write.html (chained assignment, pandas 3 behaviour)",
  "Modernise this for pandas 3 / Copy-on-Write.",
  {"a": "float", "b": "int"},
"""
def f(df):
    out = df.copy()
    out['a'][out['b'] > 0] = 0.0
    out['flag'] = 0
    out['flag'][out['a'].isna()] = 1
    return out
"""),
T(7, UG+"indexing.html#indexing-query",
  "Use query() for the filter.",
  {"a": "int", "b": "str", "c": "float"},
"""
def f(df):
    return df[(df['a'] > 3) & (df['b'] == 'x') | (df['c'] < 0.5)]
"""),
T(8, UG+"window.html#rolling-window",
  "Replace the loop with rolling().",
  {"v": "float"},
"""
def f(df):
    res = []
    vals = df['v'].tolist()
    for i in range(len(vals)):
        w = vals[max(0, i - 2):i + 1]
        res.append(sum(w) / len(w) if len(w) == 3 else None)
    out = df.copy()
    out['ma3'] = res
    return out
"""),
T(9, UG+"reshaping.html#pivot-tables",
  "Use pivot_table instead of groupby/unstack.",
  {"region": "str", "prod": "str", "sales": "float"},
"""
def f(df):
    return df.groupby(['region', 'prod'])['sales'].sum().unstack('prod').fillna(0)
"""),
T(10, UG+"text.html#splitting-and-replacing-strings",
  "Use the .str accessor instead of apply.",
  {"code": "str"},
"""
def f(df):
    out = df.copy()
    out['prefix'] = out['code'].apply(lambda s: s.split('-')[0])
    out['n'] = out['code'].apply(lambda s: len(s))
    return out
"""),
T(11, UG+"timeseries.html (SO https://stackoverflow.com/q/26105804)",
  "Make this vectorised using the dt accessor.",
  {"ts": "timestamp", "v": "float"},
"""
def f(df):
    out = df.copy()
    out['month'] = out['ts'].apply(lambda d: d.strftime('%Y-%m'))
    return out.groupby('month')['v'].sum().reset_index()
"""),
T(12, UG+"merging.html (lookup-in-loop anti-pattern, SO https://stackoverflow.com/q/53645882)",
  "Replace the per-row lookup with a merge.",
  {"k": "int", "v": "float"},
"""
def f(df):
    lookup = pd.DataFrame({'k': [1, 2, 3, 4], 'name': ['a', 'b', 'c', 'd']})
    names = []
    for k in df['k']:
        hit = lookup.loc[lookup['k'] == k, 'name']
        names.append(hit.iloc[0] if len(hit) else None)
    out = df.copy()
    out['name'] = names
    return out
"""),
T(13, UG+"groupby.html#cumulative-operations",
  "Replace the loop with groupby.cumsum.",
  {"acct": "str", "amt": "float"},
"""
def f(df):
    run = {}
    res = []
    for a, x in zip(df['acct'], df['amt']):
        run[a] = run.get(a, 0) + x
        res.append(run[a])
    out = df.copy()
    out['running'] = res
    return out
"""),
T(14, "https://stackoverflow.com/questions/17775935/sql-like-window-functions-in-pandas-row-numbering-in-python-pandas-dataframe",
  "Use groupby.rank rather than sort and cumcount.",
  {"grp": "str", "score": "float"},
"""
def f(df):
    out = df.sort_values(['grp', 'score'], ascending=[True, False]).copy()
    out['rk'] = out.groupby('grp').cumcount() + 1
    return out
"""),
T(15, "https://stackoverflow.com/questions/22391433/count-the-frequency-that-a-value-occurs-in-a-dataframe-column",
  "Use value_counts.",
  {"cat": "str"},
"""
def f(df):
    return df.groupby('cat').size().reset_index(name='n').sort_values('n', ascending=False)
"""),
T(16, "https://pandas.pydata.org/docs/whatsnew/v2.0.0.html (DataFrame.append removed)",
  "DataFrame.append is gone; fix this for current pandas and make it efficient.",
  {"a": "int", "b": "float"},
"""
def f(df):
    out = pd.DataFrame(columns=df.columns)
    for _, r in df.iterrows():
        if r['a'] % 2 == 0:
            out = pd.concat([out, r.to_frame().T], ignore_index=True)
    return out
"""),
T(17, UG+"basics.html#replacing-values-with-map (Series.map vs replace)",
  "Simplify with replace().",
  {"code": "str"},
"""
def f(df):
    m = {'a': 'Alpha', 'b': 'Beta'}
    out = df.copy()
    out['name'] = out['code'].map(m)
    out['name'] = out['name'].fillna(out['code'])
    return out
"""),
T(18, "https://pandas.pydata.org/docs/whatsnew/v1.0.0.html (nested-renamer removal) / "+UG+"groupby.html#named-aggregation",
  "Modernise the aggregation with named aggregation.",
  {"g": "str", "x": "float", "y": "float"},
"""
def f(df):
    r = df.groupby('g').agg({'x': ['sum', 'mean'], 'y': 'max'})
    r.columns = ['_'.join(c) for c in r.columns]
    return r.reset_index()
"""),
T(19, UG+"indexing.html#indexing-with-isin",
  "Use isin instead of the chain of ORs.",
  {"city": "str", "n": "int"},
"""
def f(df):
    return df[(df['city'] == 'Paris') | (df['city'] == 'Rome') | (df['city'] == 'Oslo')]
"""),
T(20, "https://stackoverflow.com/questions/27842613/pandas-groupby-then-sort-within-groups",
  "Make this faster; avoid groupby.apply.",
  {"g": "str", "v": "float"},
"""
def f(df):
    return df.groupby('g', group_keys=False).apply(lambda x: x.nlargest(2, 'v'))
"""),
T(21, UG+"groupby.html#taking-the-first-rows-of-each-group",
  "Replace the groupby/first with drop_duplicates.",
  {"k": "int", "a": "float", "b": "str"},
"""
def f(df):
    return df.groupby('k', as_index=False).first()
"""),
T(22, UG+"timeseries.html#resampling",
  "Use resample instead of Grouper.",
  {"ts": "timestamp", "v": "float"},
"""
def f(df):
    return df.groupby(pd.Grouper(key='ts', freq='D'))['v'].sum().reset_index()
"""),
T(23, UG+"reshaping.html#reshaping-by-melt",
  "Replace the loop and concat with melt.",
  {"id": "int", "q1": "float", "q2": "float", "q3": "float"},
"""
def f(df):
    parts = []
    for c in ['q1', 'q2', 'q3']:
        p = df[['id', c]].rename(columns={c: 'value'})
        p['quarter'] = c
        parts.append(p)
    return pd.concat(parts, ignore_index=True)
"""),
T(24, UG+"text.html#testing-for-strings-that-match-or-contain-a-pattern",
  "Simplify this filter.",
  {"name": "str", "v": "int"},
"""
def f(df):
    m = df['name'].str.contains('^ab', regex=True, na=False) | df['name'].str.startswith('cd', na=False)
    return df[m == True]
"""),
T(25, "https://pandas.pydata.org/docs/whatsnew/v2.1.0.html (fillna method deprecated; adapted to run on pandas 3)",
  "Use groupby.ffill / bfill directly instead of transform with lambdas.",
  {"g": "str", "v": "float"},
"""
def f(df):
    out = df.copy()
    out['v'] = out.groupby('g')['v'].transform(lambda s: s.ffill())
    out['w'] = out.groupby('g')['v'].transform(lambda s: s.bfill())
    return out
"""),
T(26, "https://stackoverflow.com/questions/21702342/creating-a-new-column-based-on-if-elif-else-condition",
  "Use pd.cut instead of the nested np.where.",
  {"age": "float"},
"""
def f(df):
    out = df.copy()
    out['band'] = np.where(out['age'] < 18, 'minor',
                  np.where(out['age'] < 65, 'adult', 'senior'))
    return out
"""),
T(27, UG+"basics.html#sorting",
  "Simplify the sort.",
  {"a": "int", "b": "float"},
"""
def f(df):
    out = df.sort_values('b', ascending=False, kind='stable')
    out = out.sort_values('a', ascending=True, kind='stable')
    return out.reset_index(drop=True)
"""),
T(28, "https://stackoverflow.com/questions/15705630/get-the-rows-which-have-the-max-value-in-groups-using-groupby",
  "Avoid groupby.apply; use sort_values and drop_duplicates.",
  {"g": "str", "v": "float", "w": "int"},
"""
def f(df):
    return df.groupby('g').apply(lambda x: x.loc[x['v'].idxmax()]).reset_index(drop=True)
"""),
T(29, UG+"timeseries.html#converting-to-timestamps",
  "Vectorise the date parsing.",
  {"s": "str", "v": "int"},
"""
def f(df):
    def p(x):
        try:
            return pd.to_datetime(x)
        except Exception:
            return pd.NaT
    out = df.copy()
    out['d'] = out['s'].apply(p)
    return out
"""),
T(30, UG+"computation.html#percent-change",
  "Replace the loop with diff() / shift().",
  {"v": "float"},
"""
def f(df):
    d = [None]
    vals = df['v'].tolist()
    for i in range(1, len(vals)):
        d.append(vals[i] - vals[i - 1])
    out = df.copy()
    out['delta'] = d
    return out
"""),
T(31, UG+"groupby.html#aggregation",
  "Replace groupby.apply with agg.",
  {"g": "str", "x": "float", "w": "float"},
"""
def f(df):
    return df.groupby('g').apply(lambda d: pd.Series({'tot': d['x'].sum(), 'avg_w': d['w'].mean(), 'n': len(d)})).reset_index()
"""),
T(32, UG+"groupby.html#filtration",
  "Use duplicated instead of groupby.filter.",
  {"k": "str", "v": "int"},
"""
def f(df):
    return df.groupby('k').filter(lambda g: len(g) > 1)
"""),
T(33, UG+"text.html#string-methods",
  "Use vectorised .str methods instead of apply.",
  {"name": "str"},
"""
def f(df):
    out = df.copy()
    out['clean'] = out['name'].apply(lambda s: s.strip().lower().replace('  ', ' '))
    return out
"""),
T(34, UG+"basics.html#clip (SO https://stackoverflow.com/q/19998774)",
  "Use clip.",
  {"v": "float", "w": "float"},
"""
def f(df):
    out = df.copy()
    out.loc[out['v'] < 0, 'v'] = 0
    out.loc[out['w'] > 100, 'w'] = 100
    return out
"""),
T(35, UG+"groupby.html#aggregation (SO https://stackoverflow.com/q/38174155)",
  "Use nunique directly instead of the lambda.",
  {"g": "str", "u": "str", "x": "float"},
"""
def f(df):
    return df.groupby('g').agg(users=('u', lambda s: len(set(s))), total=('x', 'sum')).reset_index()
"""),
]
