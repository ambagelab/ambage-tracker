"""香港 政府統計処 Trade-IDDS API からの取得（月次、HKHS 8桁、数量・金額）。

仕様：https://tradeidds.censtatd.gov.hk/PageID/ApiSpec（2026-11-29 確認）
- 輸入（ttype=1）は原産国別（coclass=C, co=ALL）
- 地場輸出（ttype=2）・再輸出（ttype=3）は仕向先別（ccclass=C, cc=ALL）
- 数量（QCm）は KILOGRAM、金額（VCm）は HK$ '000。sv=QCm,VCm で同時に取得できる
- 年の値：sv=QCy,VCy（Annual/Year-to-date）。freq=A・period=YYYY,YYYY で年の合計、freq=M・period=YYYYMM,YYYYMM で
  その年の1月からその月までの累計となる（DATA.GOV.HK の API の説明、2026-12-01 確認）。後の修正は年の累計にだけ反映される
  ため（政府統計処の回答、2026-12-01）、年の合計には年の累計を用いる（fetch_annual）
- 輸入の積出国：輸入は、原産国（coclass/co）のほか、積出国（ccclass/cc）でも照会できる（同上）。原産国×積出国の組合せの
  照会を試み、受け付けられなければ積出国別だけで照会する（fetch_routes）。
  原産国と積出国をともに ALL とする照会は受け付けられない（「All Origins and All Consignments are mutually exclusive」、
  2026-12-01 確認）。原産国を1つに絞り、積出国を ALL とする照会は fetch_routes_by_origin で試す。積出国別の行は partner_basis="consignment" とし、
  原産国が分かる場合は origin 列に入れる。原産国別の行と二重に数えないよう、統合（warehouse）には入れず、
  data/supplementary/ に別に保存する（年の値も同じ）
  年の累計（sv=QCy,VCy）も積出国別に照会できる（2026-12-22 確認。fetch_annual の import_basis="consignment"）
- 数量の figure が空文字で cellfootnoteEN に「N.A.」が付くセルには2種類がある（2026-11-30、2015〜2026年の全セルで確認）
  - 金額が「Nil record for value」のセル：その月に取引がない（期間をまとめて照会すると、一度でも記録のある相手国について
    全ての月のセルが返り、取引のない月はこの形になる）→ 数量0（quantity_status="nil"）とする
  - 金額に数値があるセル：取引はあるが数量が公表されていない → 数量は欠損（quantity_status="not_available"）とする
- 注意：年内の過去月の修正は年の累計にだけ反映されるため、月の合計は年の累計と一致しないことがある
- 利用の上限：API には予告なく変わる利用の上限がある（仕様書）。上限に達した場合（status 2）や混雑時（status 3）は、
  間隔を広げながら待って再試行する。取得済みの範囲は証拠ログ（data/raw/manifest.jsonl）から再利用するため、
  途中で止まっても、再実行すれば続きから取得できる
- 未公表の月：期間の末尾が未公表の月の場合（「Period code (YYYYMM) is not defined」）は、末尾を1か月ずつ縮めて取得する
- 記録なし：照会の期間に記録が1件もない場合、API は誤り（status 1、「No record found」）を返す（2026-12-01、03019290 の地場輸出で確認）。
  これは取引がないことを意味するため、0件の取得として扱い、原データ（応答）を証拠ログに残し、取得の範囲に含める
- 転送とクッキー：最初の照会に対して、サイトはクッキーの確認のための転送（302、「/api/<識別子>/get?CheckCookie=yes&…」）を返す
  （2026-11-30 確認）。クッキーを送らない場合は「Access denied」（status 4。利用の集計のためにクッキーを
  有効にするよう求める旨の注記）となる（2026-11-30 確認）。転送をたどり、クッキーを保持する接続で照会する。
  クッキーは取得の実行中だけ接続の中に保持し、保存しない
利用条件：DATA.GOV.HK の利用条件（商用・非商用とも無償で再利用可、出典の明示が必要）
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Iterable, Optional

import numpy as np
import pandas as pd

from ..countries import iso2_to_iso3
from ..evidence import store_raw

API_URL = "https://tradeidds.censtatd.gov.hk/api/get"
SOURCE_ID = "hk_censtatd_idds"
REPORTER = "HKG"
TTYPE = {"import": "1", "domestic_export": "2", "re_export": "3"}
# 統計量：(sv, freq)。monthly は月の値、annual は年の合計（年の累計）、ytd はその年の1月からその月までの累計
STATS = {"monthly": ("QCm,VCm", "M"), "annual": ("QCy,VCy", "A"), "ytd": ("QCy,VCy", "M")}
QUANTITY_SV, VALUE_SV = {"QCm", "QCy"}, {"VCm", "VCy"}
# 輸入の相手国の基準：origin（原産国別。既定）、consignment（積出国別）、origin_consignment（原産国×積出国）
IMPORT_BASES = ("origin", "consignment", "origin_consignment")
LICENCE = "DATA.GOV.HK Terms and Conditions of Use (free re-use for commercial and non-commercial purposes; attribution required)"


def _period_param(start: str, end: str, stat: str) -> str:
    if stat == "annual":
        return f"{start[:4]},{end[:4]}"
    return f"{start.replace('-', '')},{end.replace('-', '')}"


def build_query(code: str, flow: str, start: str, end: str, stat: str = "monthly", import_basis: str = "origin",
                origin_code: Optional[str] = None) -> dict:
    """照会の条件。月の値・原産国別（既定）の条件は、取得済みの原データを再利用できるよう、従来と同じにする。

    origin_code（例：HT）を与えると、原産国×積出国の照会で、原産国をその国に絞る（積出国は ALL）。
    """
    if stat not in STATS:
        raise ValueError(f"unknown stat: {stat}")
    if import_basis not in IMPORT_BASES:
        raise ValueError(f"unknown import_basis: {import_basis}")
    sv, freq = STATS[stat]
    params = {
        "lang": "EN",
        "sv": sv,
        "freq": freq,
        "period": _period_param(start, end, stat),
        "ttype": TTYPE[flow],
        "codeclass": f"HKHS{len(code)}",
        "code": code,
    }
    if flow == "import":
        if import_basis in ("origin", "origin_consignment"):
            params.update({"coclass": "C", "co": origin_code if (origin_code and import_basis == "origin_consignment") else "ALL"})
        if import_basis in ("consignment", "origin_consignment"):
            params.update({"ccclass": "C", "cc": "ALL"})
    else:
        params.update({"ccclass": "C", "cc": "ALL"})
    return params


def _notes(record: dict) -> str:
    fn = record.get("cellfootnoteEN")
    if isinstance(fn, list):
        return " ".join(str(x) for x in fn)
    return str(fn or "")


def _number(fig) -> float:
    return float(str(fig).replace(",", "").strip())


def _month(period) -> str:
    digits = re.sub(r"\D", "", str(period))
    return f"{digits[:4]}-{digits[4:6]}"


def _period_label(period, stat: str) -> str:
    """年の合計は年（YYYY）、月の値と年の途中の累計は月（YYYY-MM）とする。"""
    if stat == "annual":
        return re.sub(r"\D", "", str(period))[:4]
    return _month(period)


def _bases(flow: str, import_basis: str):
    """(相手国の項目, 原産国の項目, partner_basis)。輸出は仕向先、輸入は照会の基準による。"""
    if flow != "import":
        return "cc", None, "destination"
    if import_basis == "origin":
        return "co", None, "origin"
    if import_basis == "consignment":
        return "cc", None, "consignment"
    return "cc", "co", "consignment"  # origin_consignment：相手国は積出国、原産国は origin 列


def parse_payload(payload: dict, flow: str, stat: str = "monthly", import_basis: str = "origin",
                  origin_code: Optional[str] = None) -> pd.DataFrame:
    """Trade-IDDS の JSON を、数量と金額を1行にまとめた正規化済みの行に変換する。

    stat="annual" の行の period は年（YYYY）、それ以外は月（YYYY-MM。ytd はその月までの累計）とする。
    """
    status = payload.get("header", {}).get("status", {})
    if status.get("code") != 0:
        raise RuntimeError(f"Trade-IDDS error: {status.get('name')} {status.get('message')}")
    partner_key, origin_key, basis = _bases(flow, import_basis)
    cells: dict = {}
    units: dict = {}
    for r in payload.get("dataSet", []) or []:
        origin2 = (r.get(origin_key) or origin_code) if origin_key else None  # 原産国を絞った照会では、応答に原産国がなくても補う
        key = (r["period"], r.get(partner_key), origin2, r.get("code"))
        name = r.get(partner_key + "DescEN")
        if origin_key:
            name = f"{name or r.get(partner_key) or ''} (origin: {r.get(origin_key + 'DescEN') or origin2 or ''})"
        d = cells.setdefault(key, {"quantity": np.nan, "value": np.nan, "status": "missing", "name": name})
        notes = _notes(r)
        fig = r.get("figure")
        if r.get("sv") in QUANTITY_SV:
            if r.get("unitEN"):
                units[r.get("code")] = r["unitEN"]
            if fig not in ("", None):
                d["quantity"], d["status"] = _number(fig), "reported"
            elif "N.A." in notes:
                d["status"] = "not_available"
            elif "Nil" in notes:
                d["quantity"], d["status"] = 0.0, "reported"
        elif r.get("sv") in VALUE_SV:
            if fig not in ("", None):
                d["value"] = _number(fig)
            elif "Nil" in notes:
                d["value"] = 0.0
    rows = []
    for d in cells.values():
        # 数量が N.A. で金額が Nil のセルは、取引のない月（年）である
        if d["status"] == "not_available" and d["value"] == 0.0:
            d["quantity"], d["status"] = 0.0, "nil"
    for (period, partner2, origin2, code), d in cells.items():
        unit = units.get(code, "KILOGRAM")
        rows.append(
            {
                "source_id": SOURCE_ID,
                "reporter": REPORTER,
                "partner": iso2_to_iso3(partner2),
                "partner_basis": basis,
                "flow": flow,
                "period": _period_label(period, stat),
                "code_scheme": f"HKHS-{len(code)}",
                "national_code": code,
                "quantity": d["quantity"],
                "quantity_unit": "KG" if unit.upper() == "KILOGRAM" else unit,
                "value": d["value"],
                "currency": "HKD",
                "value_scale": 1000.0,
                "origin": iso2_to_iso3(origin2) if origin_key else None,
                "quantity_status": d["status"],
                "note": d["name"] or "",
            }
        )
    return pd.DataFrame(rows)


def year_chunks(start: str, end: str):
    y0, y1 = int(start[:4]), int(end[:4])
    for y in range(y0, y1 + 1):
        s = start if y == y0 else f"{y}-01"
        e = end if y == y1 else f"{y}-12"
        yield s, e


class FetchError(RuntimeError):
    pass


class QueryRejected(FetchError):
    """照会の条件が受け付けられなかった（利用の上限や通信の誤りとは区別する）。"""


def make_client(transport=None):
    """転送（302）をたどり、クッキーを保持する接続を作る。transport は試験用。"""
    import httpx

    return httpx.Client(
        timeout=120,
        follow_redirects=True,
        headers={"User-Agent": "AmbageLab-research/0.1"},
        transport=transport,
    )


RETRY_CODES = {2, 3}  # 2：利用の上限、3：混雑
PERIOD_NOT_DEFINED = re.compile(r"Period code \((\d{4}|\d{6})\) is not defined")
MAX_YTD_STEPS = 3  # 年の途中の累計で、未公表の月から遡る回数の上限
NO_RECORD = re.compile(r"No record found", re.I)
EMPTY_PAYLOAD = {"header": {"status": {"code": 0, "name": "No record found"}}, "dataSet": []}


def _status(payload: dict) -> dict:
    return (payload or {}).get("header", {}).get("status", {}) or {}


def _cached(data_dir: Path, params: dict):
    """同じ条件で取得に成功した原データが証拠ログにあれば、それを返す（再実行時の再利用）。"""
    manifest = Path(data_dir) / "raw" / "manifest.jsonl"
    if not manifest.exists():
        return None
    found = None
    for line in manifest.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if rec.get("source_id") == SOURCE_ID and rec.get("params") == params:
            found = rec
    if not found:
        return None
    path = Path(data_dir) / found["file"]
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    st = _status(payload)
    if st.get("code") == 0:
        return payload, found
    if st.get("code") == 1 and NO_RECORD.search(" ".join(st.get("message") or [])):
        return EMPTY_PAYLOAD, found  # 記録なし（0件）として再利用する
    return None


def _request(client, params: dict, sleep, max_wait: float, log):
    """1回の照会。利用の上限・混雑のときは、間隔を広げながら max_wait 秒まで待って再試行する。"""
    waited, delay = 0.0, 30.0
    while True:
        resp = client.get(API_URL, params=params)
        if 300 <= resp.status_code < 400:
            raise FetchError(f"香港の統計サイトが転送（{resp.status_code}）を返し、たどれませんでした（転送先：{resp.headers.get('location')}）")
        resp.raise_for_status()
        try:
            payload = resp.json()
        except ValueError:
            raise FetchError(
                "香港の統計サイトが、データ（JSON）ではなく画面などを返しました。"
                f"時間をおいて再実行してください（応答の先頭：{resp.text[:120]!r}）"
            )
        st = _status(payload)
        if st.get("code") not in RETRY_CODES:
            return resp, payload
        if waited >= max_wait:
            raise FetchError(
                f"Trade-IDDS：{st.get('name')}。{int(waited)}秒待っても解除されませんでした。"
                "上限は1日単位の可能性があるため、数時間後か翌日に同じ命令を再実行してください（取得済みの分は再利用されます）"
            )
        log(f"  {st.get('name')}（{st.get('description', '')}）：{int(delay)}秒待って再試行します")
        sleep(delay)
        waited += delay
        delay = min(delay * 2, 300.0)


def _period_code(p: str, stat: str) -> str:
    return p[:4] if stat == "annual" else p.replace("-", "")


def _step_back(p: str, stat: str) -> str:
    return str(int(p[:4]) - 1) if stat == "annual" else str(pd.Period(p, "M") - 1)


def _chunks(s: str, e: str, stat: str) -> list:
    if stat == "annual":
        return [(str(y), str(y)) for y in range(int(s[:4]), int(e[:4]) + 1)]
    return list(year_chunks(s, e))


def _covered_periods(s: str, e: str, stat: str) -> list:
    if stat == "annual":
        return [str(y) for y in range(int(s[:4]), int(e[:4]) + 1)]
    if stat == "ytd":
        return [e]
    return [str(p) for p in pd.period_range(s, e, freq="M")]


def _raw_name(code: str, flow: str, s: str, e: str, stat: str, import_basis: str, origin_code: Optional[str] = None) -> str:
    """原データのファイル名。月の値・原産国別は従来どおり「<コード>_<流れ>_<開始>_<終了>.json」とする。"""
    tags = [flow]
    if flow == "import" and import_basis != "origin":
        tags.append(import_basis)
    if flow == "import" and origin_code:
        tags.append(f"co-{origin_code}")
    if stat != "monthly":
        tags.append(stat)
    return f"{code}_{'_'.join(tags)}_{s}_{e}.json"


def _fetch_flow(client, code, flow, start, end, data_dir, sleep, max_wait, pause, log, stat="monthly", import_basis="origin",
                origin_code=None):
    """1つの流れを取得する。まず期間全体を1回で照会し、受け付けられなければ年ごとに分ける。

    返り値：(取得した期間と応答の一覧, 開始, 終了)。未公表の月（年）を除いた場合は、縮めた開始・終了を返す。
    """
    done, pending, split, steps = [], [(start, end)], False, 0
    label = flow if (flow != "import" or import_basis == "origin") else f"{flow}（{import_basis}）"
    if flow == "import" and origin_code:
        label = f"{label}・原産国 {origin_code}"
    if stat != "monthly":
        label = f"{label}・{stat}"
    while pending:
        s, e = pending.pop(0)
        params = build_query(code, flow, s, e, stat, import_basis, origin_code)
        cached = _cached(data_dir, params)
        if cached:
            payload, rec = cached
            log(f"  {label} {s}〜{e}：取得済みの原データを再利用します")
            done.append((s, e, payload, rec))
            continue
        resp, payload = _request(client, params, sleep, max_wait, log)
        st = _status(payload)
        if st.get("code") == 1:
            msg = " ".join(st.get("message") or [])
            if NO_RECORD.search(msg):
                rec = store_raw(resp.content, data_dir=data_dir, source_id=SOURCE_ID,
                                filename=_raw_name(code, flow, s, e, stat, import_basis, origin_code),
                                url=str(resp.url), params=params, licence=LICENCE, note="No record found（記録なし）")
                log(f"  {label} {s}〜{e}：記録なし（0件）")
                done.append((s, e, EMPTY_PAYLOAD, rec))
                sleep(pause)
                continue
            m = PERIOD_NOT_DEFINED.search(msg)
            if m and m.group(1) == _period_code(e, stat):
                if e > s:
                    e2 = _step_back(e, stat)
                    log(f"  {e} は未公表のため、{e2} までを取得します")
                    pending.insert(0, (s, e2))
                    end = e2
                    continue
                if stat == "ytd" and steps < MAX_YTD_STEPS:
                    steps += 1
                    p2 = _step_back(e, stat)
                    log(f"  {e} は未公表のため、{p2} までの累計を取得します")
                    pending.insert(0, (p2, p2))
                    start = end = p2
                    continue
            # 分類の組合せの誤りは、期間を分けても解消しないため、分けずに止める
            if not split and s[:4] != e[:4] and "classification" not in msg.lower():
                log(f"  {label}：期間全体の照会が受け付けられないため、年ごとに分けて取得します（{msg}）")
                split = True
                pending = _chunks(s, e, stat) + pending
                continue
            raise QueryRejected(f"Trade-IDDS の照会の誤り：{msg}（条件：{params}）")
        if st.get("code") != 0:
            raise FetchError(f"Trade-IDDS：{st.get('name')} {st.get('message')}")
        rec = store_raw(
            resp.content,
            data_dir=data_dir,
            source_id=SOURCE_ID,
            filename=_raw_name(code, flow, s, e, stat, import_basis, origin_code),
            url=str(resp.url),
            params=params,
            licence=LICENCE,
        )
        log(f"  {label} {s}〜{e}：{len(payload.get('dataSet') or [])} 件")
        done.append((s, e, payload, rec))
        sleep(pause)
    return done, start, end


def fetch(
    code: str,
    start: str,
    end: str,
    data_dir: Path,
    flows: Iterable[str] = ("import", "domestic_export", "re_export"),
    client=None,
    pause: float = 3.0,
    max_wait: float = 900.0,
    sleep=time.sleep,
    log=print,
    stat: str = "monthly",
    import_basis: str = "origin",
    origin_code: Optional[str] = None,
):
    """API から取得し、原データを証拠ログに保存したうえで、正規化した行と取得の範囲を返す。

    stat：monthly（月の値。既定）、annual（年の合計。start・end は年 YYYY）、ytd（start＝end＝YYYY-MM。その月までの累計）。
    import_basis：輸入の相手国の基準（既定は origin。consignment、origin_consignment は fetch_routes から使う）。
    """
    own = client is None
    client = client or make_client()
    frames, coverage = [], []
    try:
        for flow in flows:
            done, start, end = _fetch_flow(client, code, flow, start, end, data_dir, sleep, max_wait, pause, log, stat, import_basis,
                                           origin_code)
            family = "import" if flow == "import" else "export"
            for s, e, payload, rec in done:
                df = parse_payload(payload, flow, stat, import_basis, origin_code)
                df["retrieved_at"], df["raw_sha256"], df["source_url"] = rec["retrieved_at"], rec["sha256"], rec["url"]
                frames.append(df)
                for p in _covered_periods(s, e, stat):
                    coverage.append({"source_id": SOURCE_ID, "reporter": REPORTER, "flow_family": family, "period": p, "code": code})
    finally:
        if own:
            client.close()
    frames = [f for f in frames if not f.empty]
    facts = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    return facts, pd.DataFrame(coverage).drop_duplicates()


def fetch_annual(
    code: str,
    start_year: int,
    end_year: int,
    data_dir: Path,
    flows: Iterable[str] = ("import", "domestic_export", "re_export"),
    ytd_through: Optional[str] = None,
    client=None,
    pause: float = 3.0,
    max_wait: float = 900.0,
    sleep=time.sleep,
    log=print,
    import_basis: str = "origin",
):
    """年の合計（年の累計。後の修正を含む）を取得する。未公表の年は末尾から除く。

    ytd_through（YYYY-MM。カンマ区切りで複数の月も可）を与えれば、その年の1月からその月までの累計も取得する
    （未公表なら3か月まで遡る）。返す行の period は年（YYYY）とし、statistic（annual／ytd）と through_month（累計の
    最後の月）の列を加える。
    import_basis="consignment" とすれば、輸入の年の累計を積出国別に取得する（流れは輸入だけ。
    2026年12月22日に追加。月の値と同じく、年の累計も積出国別に公表されている）。
    """
    if import_basis not in ("origin", "consignment"):
        raise ValueError(f"import_basis must be origin or consignment: {import_basis}")
    flows = ("import",) if import_basis == "consignment" else tuple(flows)
    months = [m.strip() for m in (ytd_through or "").split(",") if m.strip()]
    own = client is None
    client = client or make_client()
    frames, covs = [], []
    try:
        fa, ca = fetch(code, str(start_year), str(end_year), data_dir, flows=flows, client=client, pause=pause,
                       max_wait=max_wait, sleep=sleep, log=log, stat="annual", import_basis=import_basis)
        for df in (fa, ca):
            if not df.empty:
                df["statistic"], df["through_month"] = "annual", df["period"] + "-12"
        frames.append(fa)
        covs.append(ca)
        for month in months:
            try:
                fy, cy = fetch(code, month, month, data_dir, flows=flows, client=client, pause=pause,
                               max_wait=max_wait, sleep=sleep, log=log, stat="ytd", import_basis=import_basis)
            except QueryRejected as e:
                log(f"  [注記] 年の途中の累計は取得できませんでした（{e}）。年の合計だけを保存します")
                fy, cy = pd.DataFrame(), pd.DataFrame()
            for df in (fy, cy):
                if not df.empty:
                    df["statistic"], df["through_month"] = "ytd", df["period"]
                    df["period"] = df["period"].str[:4]
            frames.append(fy)
            covs.append(cy)
    finally:
        if own:
            client.close()
    frames = [f for f in frames if not f.empty]
    covs = [c for c in covs if not c.empty]
    facts = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    cov = pd.concat(covs, ignore_index=True).drop_duplicates() if covs else pd.DataFrame()
    return facts, cov


def fetch_routes(
    code: str,
    start: str,
    end: str,
    data_dir: Path,
    basis: str = "auto",
    client=None,
    pause: float = 3.0,
    max_wait: float = 900.0,
    sleep=time.sleep,
    log=print,
):
    """輸入を積出国別に取得する（貨物の経路の確認に使う）。

    basis="auto" では、まず原産国×積出国（origin_consignment）で照会し、受け付けられない場合や、応答に原産国と
    積出国の両方が含まれない場合は、積出国別（consignment）だけで照会する。
    返り値：(行, 取得の範囲, 用いた基準)。行の partner は積出国、origin は原産国（積出国別だけの場合は空）。
    """
    if basis not in ("auto", "origin_consignment", "consignment"):
        raise ValueError(f"unknown basis: {basis}")
    tries = ["origin_consignment", "consignment"] if basis == "auto" else [basis]
    own = client is None
    client = client or make_client()
    try:
        for i, b in enumerate(tries):
            last = i + 1 == len(tries)
            try:
                facts, cov = fetch(code, start, end, data_dir, flows=("import",), client=client, pause=pause,
                                   max_wait=max_wait, sleep=sleep, log=log, import_basis=b)
            except QueryRejected as e:
                if last:
                    raise
                log(f"  原産国×積出国の照会は受け付けられませんでした（{e}）。積出国別だけで照会します")
                continue
            if b == "origin_consignment" and not last and not facts.empty:
                if (facts["partner"] == "UNKNOWN").all() or (facts["origin"] == "UNKNOWN").all():
                    log("  応答に原産国と積出国の両方が含まれていないため、積出国別だけで照会します")
                    continue
            return facts, cov, b
    finally:
        if own:
            client.close()


def fetch_routes_by_origin(
    code: str,
    start: str,
    end: str,
    data_dir: Path,
    origins: Iterable[str],
    client=None,
    pause: float = 3.0,
    max_wait: float = 900.0,
    sleep=time.sleep,
    log=print,
):
    """原産国を1つずつ絞り、その原産国の輸入を積出国別に取得する（例：ハイチ原産の稚魚が、どの国から送られたか）。

    原産国と積出国をともに ALL とする照会は受け付けられないため、原産国ごとに照会する（1か国につき1回）。
    最初の原産国の照会が受け付けられない場合は、残りの国も同じ扱いと考えて止める（QueryRejected）。
    返り値：(行, 取得の範囲)。行の partner は積出国、origin は原産国（ISO3）とする。
    """
    origins = [o.strip().upper() for o in origins if o and o.strip()]
    if not origins:
        raise ValueError("origins is empty")
    own = client is None
    client = client or make_client()
    frames, covs = [], []
    try:
        for o in origins:
            facts, cov = fetch(code, start, end, data_dir, flows=("import",), client=client, pause=pause,
                               max_wait=max_wait, sleep=sleep, log=log, import_basis="origin_consignment", origin_code=o)
            frames.append(facts)
            if not cov.empty:
                cov = cov.assign(origin=iso2_to_iso3(o))
            covs.append(cov)
    finally:
        if own:
            client.close()
    frames = [f for f in frames if not f.empty]
    covs = [c for c in covs if not c.empty]
    facts = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    cov = pd.concat(covs, ignore_index=True).drop_duplicates() if covs else pd.DataFrame()
    return facts, cov
