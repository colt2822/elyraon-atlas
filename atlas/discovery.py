import math
import numpy as np
from scipy.stats import linregress


def discover(samples):
    arr = np.asarray(samples, dtype=float)
    if arr.ndim != 2 or arr.shape[1] < 7 or arr.shape[0] < 10:
        return {"status": "insufficient"}
    r = np.sqrt(arr[:, 1] ** 2 + arr[:, 2] ** 2 + arr[:, 3] ** 2)
    v = arr[:, 4:7]
    dt = arr[1, 0] - arr[0, 0]
    if dt <= 0 or not np.allclose(np.diff(arr[:, 0]), dt, atol=0, rtol=1e-8):
        return {"status": "insufficient"}
    a = np.linalg.norm(v[:-4] - 8 * v[1:-3] + 8 * v[3:-1] - v[4:], axis=1) / (12 * dt)
    r = r[2:-2]
    mask = (r > 0) & np.isfinite(r) & np.isfinite(a) & (a > 0)
    if mask.sum() < 10:
        return {"status": "insufficient"}
    r = r[mask]
    a = a[mask]
    rmean = float(np.mean(r))
    rrange = float(np.max(r) - np.min(r))
    if rmean <= 0 or rrange / rmean < 0.01:
        return {"status": "insufficient"}
    n = len(r)
    idx = np.arange(n)
    # Leave four unused centers so that the five-point stencils on each
    # side of the split have no velocity samples in common.
    cut = int(0.8 * n)
    test = idx >= cut
    train = idx < cut - 4
    if train.sum() < 5 or test.sum() < 1 or np.ptp(r[train]) < 0.01 * rmean:
        return {"status": "insufficient"}
    lr = np.log(r)
    la = np.log(a)
    slope, intercept, _, _, _ = linregress(lr[train], la[train])
    n_exp = float(slope)
    A = float(math.exp(intercept))
    pred = np.exp(intercept + slope * lr[test])
    rel_err = np.abs(pred - a[test]) / a[test]
    rmse = float(np.sqrt(np.mean(rel_err**2)))
    return {
        "status": "ok",
        "split": "blocked",
        "heldOut": int(test.sum()),
        "exponent": n_exp,
        "coefficient": A,
        "error": rmse,
        "count": int(train.sum()),
    }
