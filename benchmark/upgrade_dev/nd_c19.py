import numpy as np


def f(cols):
    return cols["y"].astype(np.float32) + np.float64(3)
