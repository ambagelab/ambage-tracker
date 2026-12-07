"""米国 Census Bureau International Trade API（輸出、HS10桁）からの取得。

- API キーが必要（環境変数 CENSUS_API_KEY）。キーは https://api.census.gov/data/key_signup.html で無料登録
- 変数：E_COMMODITY, COMM_LVL, CTY_CODE, CTY_NAME, ALL_VAL_MO, QTY_1_MO, UNIT_QY1, DF（2026-11-29 確認）
- 期間は「time=from YYYY-MM to YYYY-MM」で一括して照会し、受け付けられない場合は月ごとに照会する
- 未確認：DF（1=国内産、2=外国産と想定）の指定。受け付けられない場合は合計（export）として取得する
- 取得の範囲は、応答に含まれる最後の月までとする（未公表の月を「取引なし」と誤らないため）
- 地域の集計行（CTY_CODE が 0 や - で始まるもの、X を含むもの）は除く
利用条件：米国政府の著作物（パブリックドメイン）
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from ..evidence import store_raw

API_URL = "https://api.census.gov/data/timeseries/intltrade/exports/hs"
SOURCE_ID = "us_census"
REPORTER = "USA"
LICENCE = "U.S. Government work (public domain)"

# Census の国名 → ISO3（必要に応じて追加する。未登録の国は CENSUS:<コード> として残す）
NAME_TO_ISO3 = {
    "CANADA": "CAN", "MEXICO": "MEX", "CHINA": "CHN", "HONG KONG": "HKG", "JAPAN": "JPN",
    "KOREA, SOUTH": "KOR", "TAIWAN": "TWN", "VIETNAM": "VNM", "PHILIPPINES": "PHL", "THAILAND": "THA",
    "INDONESIA": "IDN", "MALAYSIA": "MYS", "SINGAPORE": "SGP", "INDIA": "IND", "MACAU": "MAC",
    "UNITED KINGDOM": "GBR", "FRANCE": "FRA", "SPAIN": "ESP", "PORTUGAL": "PRT", "GERMANY": "DEU",
    "NETHERLANDS": "NLD", "ITALY": "ITA", "BELGIUM": "BEL", "DOMINICAN REPUBLIC": "DOM", "HAITI": "HTI",
    "BRAZIL": "BRA", "DENMARK": "DNK", "IRELAND": "IRL", "BANGLADESH": "BGD", "EGYPT": "EGY", "GHANA": "GHA",
}
DF_FLOW = {"1": "domestic_export", "2": "re_export"}


def build_query(code: str, time_expr: str, key: str, df_code: Optional[str] = None) -> dict:
    params = {
        "get": "CTY_CODE,CTY_NAME,ALL_VAL_MO,QTY_1_MO,UNIT_QY1",
        "E_COMMODITY": code,
        "COMM_LVL": f"HS{len(code)}",
        "time": time_expr,
        "key": key,
    }
    if df_code:
        params["DF"] = df_code
    return params


def is_aggregate(cty_code: str) -> bool:
    c = (cty_code or "").strip()
    return not c or c.startswith(("0", "-")) or "X" in c.upper()


def _keep_totals(records: list, col: str) -> list:
    """月・相手国ごとに、地区（DISTRICT）などの合計の行（「-」や空欄）があればそれだけを残し、なければ内訳を全て残す（後で合算する）。"""
    groups: dict = {}
    for r in records:
        groups.setdefault((r["month"], r["cty"]), []).append(r)
    out = []
    for recs in groups.values():
        totals = [r for r in recs if r.get(col) in ("-", "", None)]
        out.extend(totals if totals else recs)
    return out


def parse_rows(rows: list, period: Optional[str], flow: str, code: str, df_code: Optional[str] = None) -> pd.DataFrame:
    """応答（1行目が見出し）を正規化する。

    - 行に time があればその月を使う
    - 既定で表示される DISTRICT（地区）・DF（国内産・外国産）の内訳が含まれる場合に、二重計上も取りこぼしもしないよう、
      合計の行があればそれを使い、なければ内訳を合算する（変数の一覧で、DISTRICT と DF は既定で表示されると確認した。2026-12-01）
    """
    if not rows:
        return pd.DataFrame()
    header, data = rows[0], rows[1:]
    i = {h: n for n, h in enumerate(header)}
    recs = []
    for r in data:
        cty = r[i["CTY_CODE"]]
        if is_aggregate(cty):
            continue
        recs.append({
            "cty": cty,
            "name": (r[i["CTY_NAME"]] or "").strip().upper() if "CTY_NAME" in i else "",
            "qty": float(r[i["QTY_1_MO"]]) if r[i["QTY_1_MO"]] not in (None, "") else np.nan,
            "val": float(r[i["ALL_VAL_MO"]]) if r[i["ALL_VAL_MO"]] not in (None, "") else np.nan,
            "unit": (r[i["UNIT_QY1"]] or "").strip().upper() if "UNIT_QY1" in i else "",
            "month": str(r[i["time"]] if "time" in i else period)[:7],
            "DISTRICT": r[i["DISTRICT"]] if "DISTRICT" in i else None,
            "DF": r[i["DF"]] if "DF" in i else None,
        })
    if df_code and "DF" in i:
        recs = [x for x in recs if x["DF"] == df_code]
    elif "DF" in i:
        recs = _keep_totals(recs, "DF")
    if "DISTRICT" in i:
        recs = _keep_totals(recs, "DISTRICT")
    if not recs:
        return pd.DataFrame()
    df = pd.DataFrame(recs)
    g = df.groupby(["month", "cty", "name", "unit"], dropna=False).agg(
        qty=("qty", lambda s: s.sum(min_count=1)), val=("val", lambda s: s.sum(min_count=1))).reset_index()
    return pd.DataFrame({
        "source_id": SOURCE_ID,
        "reporter": REPORTER,
        "partner": [NAME_TO_ISO3.get(n, f"CENSUS:{c}") for n, c in zip(g["name"], g["cty"])],
        "partner_basis": "destination",
        "flow": flow,
        "period": g["month"],
        "code_scheme": f"US-SCHB{len(code)}",
        "national_code": code,
        "quantity": g["qty"],
        "quantity_unit": [u or "KG" for u in g["unit"]],
        "value": g["val"],
        "currency": "USD",
        "value_scale": 1.0,
        "note": g["name"],
    })


def _cached(data_dir, params_redacted):
    """同じ条件で取得した原データが証拠ログにあれば、それを返す（キーは伏せた形で照合する）。"""
    manifest = Path(data_dir) / "raw" / "manifest.jsonl"
    if not manifest.exists():
        return None
    found = None
    for line in manifest.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if rec.get("source_id") == SOURCE_ID and rec.get("params") == params_redacted:
            found = rec
    if not found or not (Path(data_dir) / found["file"]).exists():
        return None
    return json.loads((Path(data_dir) / found["file"]).read_text(encoding="utf-8")), found


def _get(client, params, key, data_dir, filename):
    cached = _cached(data_dir, {**params, "key": "REDACTED"})
    if cached:
        return 200, cached
    resp = client.get(API_URL, params=params)
    if resp.status_code in (400, 204):
        return resp.status_code, None
    resp.raise_for_status()
    rec = store_raw(resp.content, data_dir=data_dir, source_id=SOURCE_ID, filename=filename,
                    url=str(resp.url).replace(key, "REDACTED"), params={**params, "key": "REDACTED"}, licence=LICENCE)
    return 200, (resp.json(), rec)


def fetch(code: str, start: str, end: str, data_dir: Path, key: Optional[str] = None, client=None, pause: float = 0.5, sleep=time.sleep):
    import httpx

    key = key or os.environ.get("CENSUS_API_KEY")
    if not key:
        raise RuntimeError("CENSUS_API_KEY が設定されていません（https://api.census.gov/data/key_signup.html で無料登録）")
    own = client is None
    client = client or httpx.Client(timeout=120, follow_redirects=True, headers={"User-Agent": "AmbageLab-research/0.1"})
    frames = []
    try:
        time_expr = f"from {start} to {end}"
        # 1 国内産・外国産の別に、期間を一括して照会する
        split = []
        for df_code, flow in DF_FLOW.items():
            status, got = _get(client, build_query(code, time_expr, key, df_code), key, data_dir, f"{code}_{start}_{end}_DF{df_code}.json")
            if status == 400:
                split = None
                break
            if got:
                split.append((got, flow, df_code))
            sleep(pause)
        if split is not None:
            for (rows, rec), flow, df_code in split:
                d = parse_rows(rows, None, flow, code, df_code)
                d["retrieved_at"], d["raw_sha256"], d["source_url"] = rec["retrieved_at"], rec["sha256"], rec["url"]
                frames.append(d)
        else:
            # 2 合計を一括して照会し、受け付けられなければ月ごとに照会する
            status, got = _get(client, build_query(code, time_expr, key), key, data_dir, f"{code}_{start}_{end}.json")
            if status == 400:
                for p in pd.period_range(start, end, freq="M"):
                    st, g = _get(client, build_query(code, str(p), key), key, data_dir, f"{code}_{p}.json")
                    if g:
                        d = parse_rows(g[0], str(p), "export", code)
                        d["retrieved_at"], d["raw_sha256"], d["source_url"] = g[1]["retrieved_at"], g[1]["sha256"], g[1]["url"]
                        frames.append(d)
                    sleep(pause)
            elif got:
                d = parse_rows(got[0], None, "export", code)
                d["retrieved_at"], d["raw_sha256"], d["source_url"] = got[1]["retrieved_at"], got[1]["sha256"], got[1]["url"]
                frames.append(d)
    finally:
        if own:
            client.close()
    frames = [f for f in frames if not f.empty]
    facts = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    coverage = []
    if not facts.empty:
        last = min(str(facts["period"].max()), end)
        for p in pd.period_range(start, last, freq="M"):
            coverage.append({"source_id": SOURCE_ID, "reporter": REPORTER, "flow_family": "export", "period": str(p), "code": code})
    return facts, pd.DataFrame(coverage, columns=["source_id", "reporter", "flow_family", "period", "code"])
