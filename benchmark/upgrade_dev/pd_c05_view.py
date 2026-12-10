def f(df):
    d = df[["x", "y"]].copy()
    d["x"][d["y"] > 0] = -1.0
    return d
