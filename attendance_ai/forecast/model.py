"""Forecasting engine: per-metric ridge regression on calendar + weather features, validated by
rolling-origin backtests against (a) a same-weekday naive baseline and (b) the same ridge without
weather. The best of the three is used per metric, so weather only enters a forecast when it
actually improves held-out accuracy."""
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

HORIZON = 14
LEVEL_LAG = 14  # level feature = mean of target over [t-35, t-14] so it is known at any origin <= t-14
ALPHA = 5.0
MIN_TRAIN = 60
WEATHER_FEATS = ["tmax", "tmin", "rain", "rain_yday", "humidity", "wind", "aqi_log", "heat"]
CAL_FEATS = ["dow_%d" % i for i in range(1, 7)] + ["month_end", "month_start", "dow_lag"]


def features(dates, wx):
	idx = pd.DatetimeIndex(dates)
	w = wx.reindex(idx.union(idx - pd.Timedelta(days=1))).ffill().bfill()
	f = pd.DataFrame(index=idx)
	for i in range(1, 7):
		f["dow_%d" % i] = (idx.dayofweek == i).astype(float)
	f["month_end"] = (idx.day >= 27).astype(float)
	f["month_start"] = (idx.day <= 2).astype(float)
	f["tmax"], f["tmin"] = w.loc[idx, "tmax"].values, w.loc[idx, "tmin"].values
	f["rain"] = np.log1p(w.loc[idx, "rain_mm"].values)
	f["rain_yday"] = np.log1p(w.loc[idx - pd.Timedelta(days=1), "rain_mm"].values)
	f["humidity"], f["wind"] = w.loc[idx, "humidity"].values, w.loc[idx, "wind"].values
	f["aqi_log"] = np.log(w.loc[idx, "aqi"].clip(lower=20).values)
	f["heat"] = np.maximum(0, w.loc[idx, "tmax"].values - 38)
	return f


def _level(y, dates):
	"""Trailing mean of y over [t-35, t-14] for each t in dates (NaN when not enough history)."""
	s = y.reindex(pd.date_range(y.index.min(), max(dates.max(), y.index.max())))
	lvl = s.shift(LEVEL_LAG).rolling(22, min_periods=14).mean().reindex(dates)
	beyond = dates > y.index.max()
	lvl[beyond] = lvl[beyond].fillna(y.tail(22).mean())  # horizon past the lag: hold the latest level
	return lvl


def _dow_lag(y, dates):
	"""Mean of the same weekday 2..6 weeks earlier (only observed values; NaN if none)."""
	stack = np.vstack([y.reindex(dates - pd.Timedelta(days=7 * k)).values for k in range(2, 7)])
	with np.errstate(all="ignore"):
		return np.nanmean(stack, axis=0)


def _naive(y, dates):
	"""Mean of the same weekday over the last 4 observed weeks."""
	out = []
	for d in dates:
		prev = y[(y.index < d) & (y.index.dayofweek == d.dayofweek)].tail(4)
		out.append(prev.median() if len(prev) else y.median())
	return np.array(out)


def _ridge(y, X_all, dates_pred, feats):
	"""Fit on y (index = train dates) with X_all rows for train+pred; predict dates_pred."""
	lvl_all = X_all["level"]
	train = y.index[lvl_all.reindex(y.index).notna().values]
	if len(train) < MIN_TRAIN:
		return None
	cols = feats + ["level"]
	sc = StandardScaler().fit(X_all.loc[train, cols])
	m = Ridge(alpha=ALPHA).fit(sc.transform(X_all.loc[train, cols]), y.loc[train])
	Xp = X_all.loc[dates_pred, cols].fillna(X_all.loc[train, "level"].mean())
	return m.predict(sc.transform(Xp)), (m, sc, cols)


def _resid_wx(y, X_all, dates_pred, alpha=40.0):
	"""Same-weekday lag baseline + a strongly regularised weather correction fitted on its residuals."""
	ok = X_all["dow_lag"].reindex(y.index).notna().values & X_all["level"].reindex(y.index).notna().values
	train = y.index[ok]
	if len(train) < MIN_TRAIN:
		return None
	r = y.loc[train] - X_all.loc[train, "dow_lag"]
	sc = StandardScaler().fit(X_all.loc[train, WEATHER_FEATS])
	m = Ridge(alpha=alpha).fit(sc.transform(X_all.loc[train, WEATHER_FEATS]), r)
	return X_all.loc[dates_pred, "dow_lag"].values + m.predict(sc.transform(X_all.loc[dates_pred, WEATHER_FEATS]))


def _design(y, dates_all, wx):
	X = features(dates_all, wx)
	X["level"] = _level(y, pd.DatetimeIndex(dates_all)).values
	X["dow_lag"] = _dow_lag(y, pd.DatetimeIndex(dates_all))
	X["dow_lag"] = X["dow_lag"].fillna(X["level"])
	return X


def forecast_series(y, wx, future_dates, backtest_origins=8, clip=(0.0, None)):
	"""y: Series (index=date) of a target. Returns dict with forecast, chosen model, backtest stats."""
	y = y.dropna()
	future_dates = pd.DatetimeIndex(future_dates)
	all_dates = y.index.union(future_dates)
	X = _design(y, all_dates, wx)
	lo_clip, hi_clip = clip
	cut = lambda a: np.clip(a, lo_clip, hi_clip)

	# rolling-origin backtest: train on <= origin, predict origin+1..origin+HORIZON
	errs = {"naive": [], "ridge": [], "naive_wx": [], "ridge_wx": []}
	last = y.index.max()
	for k in range(backtest_origins):
		origin = last - pd.Timedelta(days=HORIZON + 7 * k)
		ytr = y[y.index <= origin]
		test = y[(y.index > origin) & (y.index <= origin + pd.Timedelta(days=HORIZON))]
		if len(ytr) < MIN_TRAIN + LEVEL_LAG + 22 or len(test) < 5:
			continue
		Xb = _design(ytr, ytr.index.union(test.index), wx)
		errs["naive"].append(test.values - cut(_naive(ytr, test.index)))
		rw = _resid_wx(ytr, Xb, test.index)
		if rw is not None:
			errs["naive_wx"].append(test.values - cut(rw))
		for name, feats in (("ridge", CAL_FEATS), ("ridge_wx", CAL_FEATS + WEATHER_FEATS)):
			r = _ridge(ytr, Xb, test.index, feats)
			if r is not None:
				errs[name].append(test.values - cut(r[0]))

	stats = {}
	for name, e in errs.items():
		if e:
			e = np.concatenate(e)
			stats[name] = {"mae": float(np.mean(np.abs(e))), "bias": float(np.mean(e)), "q90": float(np.quantile(np.abs(e), 0.9)), "n": int(len(e))}
	if not stats:
		return None
	order = ["naive", "ridge", "naive_wx", "ridge_wx"]  # tie-break toward simpler
	best = min((m for m in order if m in stats), key=lambda m: (round(stats[m]["mae"], 6), order.index(m)))

	if best == "naive":
		pred = _naive(y, future_dates)
	elif best == "naive_wx":
		pred = _resid_wx(y, X, future_dates)
	else:
		feats = CAL_FEATS + (WEATHER_FEATS if best == "ridge_wx" else [])
		pred = _ridge(y, X, future_dates, feats)[0]
	pred = cut(pred)
	q = stats[best]["q90"]
	lift = None
	if "naive" in stats and "naive_wx" in stats and stats["naive"]["mae"] > 0:
		lift = 1 - stats["naive_wx"]["mae"] / stats["naive"]["mae"]  # does weather improve on the plain baseline?
	return {
		"dates": future_dates, "pred": pred, "lo": cut(pred - q), "hi": cut(pred + q),
		"model": best, "stats": stats, "weather_lift": lift,
	}


def event_study(y, wx, events, window=21):
	"""Weather-event impact free of seasonal drift: compare each event day with the mean of the same
	weekday within +-`window` days (excluding the day itself). Returns {name: delta, n, p}."""
	from scipy import stats as st

	y = y.dropna()
	base = []
	for d in y.index:
		nb = [d + pd.Timedelta(days=7 * k) for k in range(-window // 7, window // 7 + 1) if k]
		v = y.reindex(nb).dropna()
		base.append(v.mean() if len(v) >= 2 else np.nan)
	resid = y - np.array(base)
	w = wx.reindex(y.index)
	out = {}
	for name, (cond, label) in events.items():
		mask = cond(w).fillna(False).values & resid.notna().values
		n = int(mask.sum())
		if n < 3:
			out[name] = {"label": label, "delta": None, "n": n, "p": None}
			continue
		r = resid[mask]
		out[name] = {"label": label, "delta": float(r.mean()), "n": n, "p": float(st.ttest_1samp(r, 0).pvalue)}
	return out
