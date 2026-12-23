import json
import math

import pytest

from ambage_tracker.connectors import hk_idds, manual_file, us_census
from ambage_tracker.schema import validate_facts


def test_hk_build_query():
    q = hk_idds.build_query("03019210", "import", "2024-01", "2024-12")
    assert (q["codeclass"], q["coclass"], q["co"], q["period"], q["sv"]) == ("HKHS8", "C", "ALL", "202401,202412", "QCm,VCm")
    q = hk_idds.build_query("03019210", "re_export", "2024-01", "2024-12")
    assert q["ttype"] == "3" and q["ccclass"] == "C" and "co" not in q


def test_hk_year_chunks():
    assert list(hk_idds.year_chunks("2023-11", "2025-02")) == [("2023-11", "2023-12"), ("2024-01", "2024-12"), ("2025-01", "2025-02")]


def _rec(co, sv, figure, notes=None, period="202401"):
    unit = "KILOGRAM" if sv == "QCm" else "HK$ '000"
    return {"period": period, "co": co, "coDescEN": co, "code": "03019210", "sv": sv, "figure": figure,
            "unitEN": unit, "cellfootnoteEN": notes or []}


def test_hk_parse_payload():
    payload = {"header": {"status": {"code": 0, "name": "Success"}}, "dataSet": [
        _rec("CA", "QCm", "1234"), _rec("CA", "VCm", "5678"),
        _rec("US", "QCm", "", ["N.A. Not available on trade quantity"]), _rec("US", "VCm", "100"),
        _rec("XA", "QCm", "1,000"), _rec("XA", "VCm", "", "- Nil record for value"),
    ]}
    df = validate_facts(hk_idds.parse_payload(payload, "import")).set_index("partner")
    assert df.loc["CAN", "quantity"] == 1234 and df.loc["CAN", "value"] == 5678 and df.loc["CAN", "period"] == "2024-01"
    assert math.isnan(df.loc["USA", "quantity"]) and df.loc["USA", "quantity_status"] == "not_available"
    assert df.loc["NESOI", "quantity"] == 1000 and df.loc["NESOI", "value"] == 0
    assert set(df["partner_basis"]) == {"origin"} and set(df["value_scale"]) == {1000.0}


def test_hk_error_status():
    with pytest.raises(RuntimeError):
        hk_idds.parse_payload({"header": {"status": {"code": 2, "name": "Usage limit"}}}, "import")


def test_us_parse_rows_skips_aggregates():
    head = ["CTY_CODE", "CTY_NAME", "ALL_VAL_MO", "QTY_1_MO", "UNIT_QY1", "E_COMMODITY", "COMM_LVL", "time"]
    rows = [head,
            ["-", "TOTAL FOR ALL COUNTRIES", "900", "3", "KG", "0301920000", "HS10", "2024-01"],
            ["0003", "EUROPEAN UNION", "1", "1", "KG", "0301920000", "HS10", "2024-01"],
            ["5820", "HONG KONG", "800", "2", "KG", "0301920000", "HS10", "2024-01"],
            ["5700", "CHINA", "100", "1", "KG", "0301920000", "HS10", "2024-01"]]
    df = validate_facts(us_census.parse_rows(rows, "2024-01", "export", "0301920000"))
    assert sorted(df["partner"]) == ["CHN", "HKG"]
    assert set(df["code_scheme"]) == {"US-SCHB10"}


def _mapping_long(**kw):
    base = dict(source_id="kr_test", reporter="KOR", code_scheme="KR-HSK10", currency="USD",
                partner_basis={"import": "origin"}, flow="import", quantity_unit="KG",
                columns={"period": "년월", "partner": "국가", "national_code": "품목", "quantity": "중량", "value": "금액"},
                period_format="%Y%m", partner_map={"홍콩": "HKG"})
    base.update(kw)
    return manual_file.FileMapping(**base)


def test_manual_long(tmp_path):
    csv = tmp_path / "kr.csv"
    csv.write_text("년월,국가,품목,중량,금액\n202401,홍콩,0301921000,\"1,100\",5000\n202402,미지국,0301921000,x,10\n", encoding="utf-8")
    facts, cov, unmapped = manual_file.import_file(csv, _mapping_long(), tmp_path / "data")
    facts = validate_facts(facts)
    assert list(facts["partner"]) == ["HKG", "UNMAPPED:미지국"]
    assert facts.loc[0, "quantity"] == 1100
    assert facts.loc[1, "quantity_status"] == "not_available" and math.isnan(facts.loc[1, "quantity"])
    assert unmapped == ["미지국"]
    assert sorted(set(cov["period"])) == ["2024-01", "2024-02"]
    manifest = (tmp_path / "data" / "raw" / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(manifest[0])["source_id"] == "kr_test"


def test_manual_missing_column_message(tmp_path):
    csv = tmp_path / "bad.csv"
    csv.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="列が見つかりません"):
        manual_file.import_file(csv, _mapping_long(), tmp_path / "data")


def _mapping_wide():
    return manual_file.FileMapping(
        source_id="jp_test", reporter="JPN", code_scheme="JP-9", currency="JPY", value_scale=1000,
        partner_basis={"import": "origin", "export": "destination"}, flow_column="Exp or Imp",
        flow_map={"1": "export", "2": "import"}, quantity_unit_column="Unit1", layout="wide_months",
        columns={"partner": "Country", "national_code": "HS"},
        wide={"year_column": "Year", "quantity_pattern": "Quantity1-{mon}", "value_pattern": "Value-{mon}"},
        partner_map={"108": "HKG"}, code_filter=["030192"])


WIDE_CSV = ("Exp or Imp,Year,HS,Country,Unit1,Quantity1-Jan,Value-Jan,Quantity1-Feb,Value-Feb\n"
            "2,2026,030192100,108,KG,1200,90000,0,0\n"
            "2,2026,030111000,108,KG,5,5,0,0\n")


def test_manual_wide_with_explicit_end(tmp_path):
    csv = tmp_path / "jp.csv"
    csv.write_text(WIDE_CSV, encoding="utf-8")
    facts, cov, _ = manual_file.import_file(csv, _mapping_wide(), tmp_path / "data", period_to="2026-02")
    facts = validate_facts(facts).set_index("period")
    assert facts.loc["2026-01", "quantity"] == 1200 and facts.loc["2026-02", "quantity"] == 0
    assert facts.loc["2026-01", "partner"] == "HKG" and facts.loc["2026-01", "flow"] == "import"
    assert set(cov["code"]) == {"030192"} and sorted(set(cov["period"])) == ["2026-01", "2026-02"]


def test_manual_wide_infers_last_month(tmp_path):
    csv = tmp_path / "jp.csv"
    csv.write_text(WIDE_CSV, encoding="utf-8")
    facts, cov, _ = manual_file.import_file(csv, _mapping_wide(), tmp_path / "data")
    assert sorted(set(facts["period"])) == ["2026-01"]  # 公表前の可能性がある2月の0は取り込まない
    assert sorted(set(cov["period"])) == ["2026-01"]


def test_hk_parse_real_payload(root):
    """実際の API の応答（2026-11-29 取得、tests/fixtures/README.md）を正しく読めること。"""
    payload = json.loads((root / "tests" / "fixtures" / "hk_idds_imports_03019210_202301_202302.json").read_text(encoding="utf-8"))
    df = validate_facts(hk_idds.parse_payload(payload, "import")).set_index(["period", "partner"])
    assert len(df) == 6
    assert (df.loc[("2023-01", "CAN"), "quantity"], df.loc[("2023-01", "CAN"), "value"]) == (627, 3637)
    assert df.loc[("2023-02", "USA"), "quantity"] == 2040
    mr = df.loc[("2023-01", "MRT")]
    assert mr["quantity"] == 0 and mr["quantity_status"] == "nil" and mr["value"] == 0  # 数量 N.A.・金額 Nil は取引なし
    assert df.loc[("2023-02", "MRT"), "quantity_unit"] == "KG"


# ---- 香港の取得の手順（利用の上限、未公表の月、期間の分割、再実行時の再利用）を、偽の応答で確かめる ----
import pandas as pd


class _Resp:
    def __init__(self, payload, status_code=200):
        self._p, self.status_code = payload, status_code
        self.content = json.dumps(payload).encode()
        self.url = "https://tradeidds.censtatd.gov.hk/api/get?test"

    def json(self):
        return self._p

    def raise_for_status(self):
        pass


class _Client:
    def __init__(self, responder):
        self.responder, self.calls = responder, []

    def get(self, url, params=None):
        self.calls.append(dict(params))
        return _Resp(self.responder(params, len(self.calls)))

    def close(self):
        pass


def _ok(params):
    s, e = params["period"].split(",")
    key = "co" if params["ttype"] == "1" else "cc"
    ds = []
    for p in pd.period_range(f"{s[:4]}-{s[4:]}", f"{e[:4]}-{e[4:]}", freq="M"):
        per = p.strftime("%Y%m")
        ds.append({"period": per, key: "CA", key + "DescEN": "CANADA", "code": params["code"], "sv": "QCm", "figure": "10", "unitEN": "KILOGRAM"})
        ds.append({"period": per, key: "CA", key + "DescEN": "CANADA", "code": params["code"], "sv": "VCm", "figure": "5", "unitEN": "HK$ '000"})
    return {"header": {"status": {"code": 0, "name": "Success"}}, "dataSet": ds}


def _fail(msg, code=1):
    return {"header": {"status": {"code": code, "name": "Fail", "message": [msg]}}}


def test_hk_fetch_waits_on_usage_limit(tmp_path):
    slept = []
    client = _Client(lambda p, n: _fail("You have reached the usage limit", code=2) if n == 1 else _ok(p))
    facts, cov = hk_idds.fetch("03019210", "2024-01", "2024-02", tmp_path, flows=("import",), client=client,
                               sleep=slept.append, log=lambda m: None)
    assert len(client.calls) == 2 and slept[0] == 30.0
    assert sorted(cov["period"]) == ["2024-01", "2024-02"] and len(facts) == 2


def test_hk_fetch_trims_unpublished_months(tmp_path):
    def responder(p, n):
        return _fail("Period code (202610) is not defined") if p["period"].endswith("202610") else _ok(p)
    client = _Client(responder)
    facts, cov = hk_idds.fetch("03019210", "2026-08", "2026-10", tmp_path, flows=("import", "re_export"), client=client,
                               sleep=lambda s: None, log=lambda m: None)
    assert sorted(set(cov["period"])) == ["2026-08", "2026-09"]
    assert len(client.calls) == 3  # 輸入で1回失敗して縮め、再輸出は縮めた期間で照会する


def test_hk_fetch_splits_by_year_when_range_rejected(tmp_path):
    def responder(p, n):
        s, e = p["period"].split(",")
        return _fail("Too many periods") if s[:4] != e[:4] else _ok(p)
    client = _Client(responder)
    facts, cov = hk_idds.fetch("03019210", "2023-11", "2024-02", tmp_path, flows=("import",), client=client,
                               sleep=lambda s: None, log=lambda m: None)
    assert len(client.calls) == 3 and sorted(cov["period"]) == ["2023-11", "2023-12", "2024-01", "2024-02"]


def test_hk_fetch_reuses_saved_raw_data(tmp_path):
    first = _Client(lambda p, n: _ok(p))
    f1, _ = hk_idds.fetch("03019210", "2024-01", "2024-03", tmp_path, flows=("import",), client=first,
                          sleep=lambda s: None, log=lambda m: None)

    def must_not_call(p, n):
        raise AssertionError("API should not be called again")
    second = _Client(must_not_call)
    f2, cov2 = hk_idds.fetch("03019210", "2024-01", "2024-03", tmp_path, flows=("import",), client=second,
                             sleep=lambda s: None, log=lambda m: None)
    assert len(f2) == len(f1) == 3 and len(cov2) == 3


def test_hk_fetch_stops_after_max_wait(tmp_path):
    client = _Client(lambda p, n: _fail("usage limit", code=2))
    with pytest.raises(hk_idds.FetchError):
        hk_idds.fetch("03019210", "2024-01", "2024-01", tmp_path, flows=("import",), client=client,
                      sleep=lambda s: None, log=lambda m: None, max_wait=60)


def test_us_parse_rows_uses_time_column():
    head = ["CTY_CODE", "CTY_NAME", "ALL_VAL_MO", "QTY_1_MO", "UNIT_QY1", "E_COMMODITY", "COMM_LVL", "time"]
    rows = [head, ["5820", "HONG KONG", "800", "2", "KG", "0301920000", "HS10", "2024-01"],
            ["5820", "HONG KONG", "900", "3", "KG", "0301920000", "HS10", "2024-02"]]
    df = us_census.parse_rows(rows, None, "export", "0301920000")
    assert list(df["period"]) == ["2024-01", "2024-02"]


def test_jp_customs_mapping_reads_real_estat_extract(root, tmp_path):
    """日本の取り込み定義（config/imports/jp_customs.yaml）で、e-Stat の実際の CSV の抜粋を読めること。"""
    m = manual_file.load_mapping(root / "config" / "imports" / "jp_customs.yaml")
    facts, cov, unmapped = manual_file.import_file(root / "tests" / "fixtures" / "jp_estat_import_2025_030192.csv", m, tmp_path,
                                                   period_from="2025-01", period_to="2025-12")
    df = validate_facts(facts)
    hk = df[(df["partner"] == "HKG") & (df["national_code"] == "030192100")].set_index("period")
    assert hk.loc["2025-01", "quantity"] == 1982 and hk.loc["2025-01", "value"] == 4379090
    assert hk.loc["2025-12", "quantity"] == 847 and set(hk["quantity_unit"]) == {"KG"}
    assert set(df["flow"]) == {"import"} and unmapped == []
    assert len(set(cov["period"])) == 12


def test_hk_fetch_follows_cookie_check_redirect(tmp_path):
    """最初の照会に302（CheckCookie=yes）が返る場合に、転送をたどってクッキー付きで取得できること。"""
    import httpx

    seen = []

    def handler(request):
        seen.append(str(request.url))
        cookie = request.headers.get("cookie", "")
        if request.url.path == "/api/get" and "tid=1" not in cookie:
            loc = "/api/93366e9a204045eeb0d4e2ca8eace422/get?CheckCookie=yes&" + request.url.query.decode()
            return httpx.Response(302, headers={"Location": loc, "Set-Cookie": "tid=1; Path=/"})
        if "CheckCookie=yes" in str(request.url):
            assert "tid=1" in cookie
        params = {k: v for k, v in request.url.params.items() if k != "CheckCookie"}
        return httpx.Response(200, json=_ok(params))

    client = hk_idds.make_client(transport=httpx.MockTransport(handler))
    facts, cov = hk_idds.fetch("03019210", "2024-01", "2024-02", tmp_path, flows=("import", "re_export"), client=client,
                               sleep=lambda s: None, log=lambda m: None)
    assert len(facts) == 4 and sorted(set(cov["period"])) == ["2024-01", "2024-02"]
    assert any("CheckCookie=yes" in u for u in seen)


def test_hk_fetch_reports_html_instead_of_json(tmp_path):
    import httpx

    client = hk_idds.make_client(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<html>check</html>")))
    with pytest.raises(hk_idds.FetchError):
        hk_idds.fetch("03019210", "2024-01", "2024-01", tmp_path, flows=("import",), client=client,
                      sleep=lambda s: None, log=lambda m: None)


def test_hk_na_quantity_with_nil_value_means_no_trade():
    payload = {"header": {"status": {"code": 0}}, "dataSet": [
        _rec("CA", "QCm", "", ["N.A. Not available on trade quantity"]), _rec("CA", "VCm", "", ["- Nil record for value"]),
        _rec("US", "QCm", "", ["N.A. Not available on trade quantity"]), _rec("US", "VCm", "250"),
    ]}
    df = validate_facts(hk_idds.parse_payload(payload, "import")).set_index("partner")
    assert df.loc["CAN", "quantity"] == 0 and df.loc["CAN", "quantity_status"] == "nil"
    assert math.isnan(df.loc["USA", "quantity"]) and df.loc["USA", "quantity_status"] == "not_available"


def test_us_parse_rows_handles_district_and_df():
    """DISTRICT（地区）と DF の内訳が既定で付く場合に、合計の行を使い、二重計上しないこと。"""
    head = ["CTY_CODE", "CTY_NAME", "ALL_VAL_MO", "QTY_1_MO", "UNIT_QY1", "E_COMMODITY", "DF", "DISTRICT", "time"]
    rows = [head,
            ["5820", "HONG KONG", "500", "1", "KG", "0301920000", "1", "01", "2024-03"],
            ["5820", "HONG KONG", "700", "2", "KG", "0301920000", "1", "13", "2024-03"],
            ["5820", "HONG KONG", "1200", "3", "KG", "0301920000", "1", "-", "2024-03"],
            ["5880", "JAPAN", "40", "1", "KG", "0301920000", "1", "01", "2024-03"],
            ["5880", "JAPAN", "60", "1", "KG", "0301920000", "1", "13", "2024-03"]]
    df = us_census.parse_rows(rows, None, "domestic_export", "0301920000", df_code="1").set_index("partner")
    # 月・相手国ごとに、地区の合計の行（「-」）があれば合計だけを使い、なければ内訳を合算する
    assert df.loc["HKG", "quantity"] == 3 and df.loc["HKG", "value"] == 1200
    assert df.loc["JPN", "quantity"] == 2 and df.loc["JPN", "value"] == 100
    rows2 = [r for r in rows if r[7] != "-"]
    df2 = us_census.parse_rows(rows2, None, "domestic_export", "0301920000", df_code="1").set_index("partner")
    # 合計の行がなければ、地区の内訳を合算する
    assert df2.loc["HKG", "quantity"] == 3 and df2.loc["JPN", "value"] == 100


CIMT_WEBAPP_CSV = (
    "\ufeffTotal exports\n"
    "Period,Commodity,Province,Country,State,Value ($),Quantity,Unit of measure\n"
    '2019-04-01,"0301.92.00 - Eels, live (Terminated 2024-12)",Canada,"Hong Kong",N/A,5000000,2000,Weight in kilograms\n'
    '2019-04-01,"0301.92.00 - Eels, live (Terminated 2024-12)",Canada,"United States",Maine,1000,100,Weight in kilograms\n'
    '2019-04-01,"0301.92.00 - Eels, live (Terminated 2024-12)",Canada,"United States",New York,500,50,Weight in kilograms\n'
    "\n\n"
    "How to cite: Statistics Canada. Canadian International Merchandise Trade Web Application\n"
    "https://www150.statcan.gc.ca/n1/pub/71-607-x/71-607-x2021004-eng.htm\n"
    "Accessed date: 2026-12-01\n"
)


def test_cimt_webapp_mapping_reads_report_csv(root, tmp_path):
    """カナダの CIMT ウェブアプリの report.csv：表題・注記の行を除き、品目コードを取り出し、米国の州を国にまとめる。"""
    csv = tmp_path / "report.csv"
    csv.write_text(CIMT_WEBAPP_CSV, encoding="utf-8")
    m = manual_file.load_mapping(root / "config" / "imports" / "ca_cimt_webapp.yaml")
    facts, cov, unmapped = manual_file.import_file(csv, m, tmp_path / "data", period_from="2019-04", period_to="2019-04")
    assert not unmapped and facts.attrs["rows_dropped"] == 3
    f = facts.set_index("partner")
    assert set(f.index) == {"HKG", "USA"}
    assert f.loc["USA", "quantity"] == 150 and f.loc["USA", "value"] == 1500 and f.loc["USA", "note"] == "United States"
    assert (facts["national_code"] == "03019200").all() and (facts["flow"] == "export").all()
    assert (facts["period"] == "2019-04").all() and (facts["quantity_unit"] == "KGM").all()
    assert set(cov["flow_family"]) == {"export"}



# ---- 香港の年の合計（年の累計）と、輸入の積出国別の取得 ----
from ambage_tracker.schema import YEAR_RE


def _ok_any(params):
    """sv・freq・相手国の基準（co／cc）に応じた偽の応答。原産国は US、積出国（仕向先）は CA とする。"""
    s, e = params["period"].split(",")
    qsv, vsv = params["sv"].split(",")
    if params["freq"] == "A":
        periods = [str(y) for y in range(int(s), int(e) + 1)]
    else:
        periods = [p.strftime("%Y%m") for p in pd.period_range(f"{s[:4]}-{s[4:]}", f"{e[:4]}-{e[4:]}", freq="M")]
    names = {"co": ("US", "UNITED STATES OF AMERICA"), "cc": ("CA", "CANADA")}
    ds = []
    for per in periods:
        for sv, fig, unit in ((qsv, "10", "KILOGRAM"), (vsv, "5", "HK$ '000")):
            rec = {"period": per, "code": params["code"], "sv": sv, "figure": fig, "unitEN": unit}
            for k in ("co", "cc"):
                if k in params:
                    rec[k], rec[k + "DescEN"] = names[k]
            ds.append(rec)
    return {"header": {"status": {"code": 0, "name": "Success"}}, "dataSet": ds}


def test_hk_build_query_variants():
    # 月の値・原産国別の条件は従来と同じ（取得済みの原データを再利用できること）
    assert hk_idds.build_query("03019210", "import", "2024-01", "2024-12") == {
        "lang": "EN", "sv": "QCm,VCm", "freq": "M", "period": "202401,202412", "ttype": "1",
        "codeclass": "HKHS8", "code": "03019210", "coclass": "C", "co": "ALL"}
    a = hk_idds.build_query("03019210", "re_export", "2015", "2025", stat="annual")
    assert (a["sv"], a["freq"], a["period"], a["ccclass"], a["cc"]) == ("QCy,VCy", "A", "2015,2025", "C", "ALL")
    y = hk_idds.build_query("03019210", "import", "2026-10", "2026-10", stat="ytd")
    assert (y["sv"], y["freq"], y["period"], y["co"]) == ("QCy,VCy", "M", "202610,202610", "ALL")
    c = hk_idds.build_query("03019210", "import", "2024-01", "2024-12", import_basis="consignment")
    assert (c["ccclass"], c["cc"]) == ("C", "ALL") and "co" not in c
    x = hk_idds.build_query("03019210", "import", "2024-01", "2024-12", import_basis="origin_consignment")
    assert (x["coclass"], x["co"], x["ccclass"], x["cc"]) == ("C", "ALL", "C", "ALL")
    with pytest.raises(ValueError):
        hk_idds.build_query("03019210", "import", "2024-01", "2024-12", stat="weekly")


def test_hk_parse_annual_payload():
    payload = {"header": {"status": {"code": 0}}, "dataSet": [
        {"period": "2024", "cc": "JP", "ccDescEN": "JAPAN", "code": "03019210", "sv": "QCy", "figure": "1,500", "unitEN": "KILOGRAM"},
        {"period": "2024", "cc": "JP", "ccDescEN": "JAPAN", "code": "03019210", "sv": "VCy", "figure": "9000", "unitEN": "HK$ '000"},
        {"period": "2024", "cc": "KR", "ccDescEN": "KOREA", "code": "03019210", "sv": "QCy", "figure": "", "unitEN": "KILOGRAM",
         "cellfootnoteEN": ["N.A. Not available on trade quantity"]},
        {"period": "2024", "cc": "KR", "ccDescEN": "KOREA", "code": "03019210", "sv": "VCy", "figure": "",
         "cellfootnoteEN": ["- Nil record for value"]},
    ]}
    df = validate_facts(hk_idds.parse_payload(payload, "domestic_export", stat="annual"), period_re=YEAR_RE).set_index("partner")
    assert set(df["period"]) == {"2024"} and df.loc["JPN", "quantity"] == 1500 and df.loc["JPN", "value"] == 9000
    assert df.loc["KOR", "quantity"] == 0 and df.loc["KOR", "quantity_status"] == "nil"
    with pytest.raises(ValueError):  # 年の値は、月の表（統合）には入れられない
        validate_facts(hk_idds.parse_payload(payload, "domestic_export", stat="annual"))


def test_hk_parse_origin_by_consignment_payload():
    def rec(co, cc, sv, fig):
        return {"period": "202401", "co": co, "coDescEN": co, "cc": cc, "ccDescEN": cc, "code": "03019210",
                "sv": sv, "figure": fig, "unitEN": "KILOGRAM" if sv == "QCm" else "HK$ '000"}
    payload = {"header": {"status": {"code": 0}}, "dataSet": [
        rec("US", "CA", "QCm", "100"), rec("US", "CA", "VCm", "800"), rec("CA", "CA", "QCm", "50"), rec("CA", "CA", "VCm", "300"),
        rec("US", "US", "QCm", "20"), rec("US", "US", "VCm", "200"),
    ]}
    df = validate_facts(hk_idds.parse_payload(payload, "import", import_basis="origin_consignment"))
    assert set(df["partner_basis"]) == {"consignment"}
    r = df.set_index(["partner", "origin"])
    assert r.loc[("CAN", "USA"), "quantity"] == 100 and r.loc[("CAN", "USA"), "value"] == 800
    assert r.loc[("CAN", "CAN"), "quantity"] == 50 and r.loc[("USA", "USA"), "value"] == 200


def test_hk_fetch_annual_trims_unpublished_year_and_adds_ytd(tmp_path):
    def responder(p, n):
        if p["freq"] == "A" and p["period"].endswith("2026"):
            return _fail("Period code (2026) is not defined")
        if p["freq"] == "M" and p["period"] == "202611,202611":
            return _fail("Period code (202611) is not defined")
        return _ok_any(p)
    client = _Client(responder)
    facts, cov = hk_idds.fetch_annual("03019210", 2024, 2026, tmp_path, flows=("import", "re_export"), ytd_through="2026-11",
                                      client=client, sleep=lambda s: None, log=lambda m: None)
    ann, ytd = facts[facts["statistic"] == "annual"], facts[facts["statistic"] == "ytd"]
    assert sorted(set(ann["period"])) == ["2024", "2025"] and set(ann["through_month"]) == {"2024-12", "2025-12"}
    assert set(ytd["period"]) == {"2026"} and set(ytd["through_month"]) == {"2026-10"}
    assert set(facts["partner_basis"]) == {"origin", "destination"}
    # 年の合計：輸入で1回失敗して縮め、再輸出は縮めた期間で照会する。累計：輸入で1回失敗して遡り、再輸出は遡った月で照会する
    assert len(client.calls) == 6
    assert client.calls[2]["period"] == "2024,2025" and client.calls[5]["period"] == "202610,202610"


def test_hk_fetch_annual_by_consignment(tmp_path):
    # 年の累計は積出国別にも公表されている（2026-12-22 確認）。流れは輸入だけになり、月は複数を指定できる
    client = _Client(lambda p, n: _ok_any(p))
    facts, cov = hk_idds.fetch_annual("03019210", 2024, 2025, tmp_path, ytd_through="2026-09,2026-10", import_basis="consignment",
                                      client=client, sleep=lambda s: None, log=lambda m: None)
    assert set(facts["partner_basis"]) == {"consignment"} and set(facts["flow"]) == {"import"}
    assert [c["period"] for c in client.calls] == ["2024,2025", "202609,202609", "202610,202610"]
    assert all(c["ccclass"] == "C" and c["cc"] == "ALL" and "co" not in c and c["ttype"] == "1" for c in client.calls)
    assert client.calls[0]["sv"] == "QCy,VCy" and client.calls[0]["freq"] == "A"
    ytd = facts[facts["statistic"] == "ytd"]
    assert set(ytd["through_month"]) == {"2026-09", "2026-10"} and set(ytd["period"]) == {"2026"}
    with pytest.raises(ValueError):
        hk_idds.fetch_annual("03019210", 2024, 2025, tmp_path, import_basis="origin_consignment", client=client)


def test_hk_fetch_annual_keeps_annual_when_ytd_rejected(tmp_path):
    def responder(p, n):
        return _fail("Invalid statistics for the frequency") if p["freq"] == "M" else _ok_any(p)
    client = _Client(responder)
    facts, cov = hk_idds.fetch_annual("03019210", 2024, 2025, tmp_path, flows=("import",), ytd_through="2026-10",
                                      client=client, sleep=lambda s: None, log=lambda m: None)
    assert set(facts["statistic"]) == {"annual"} and len(facts) == 2


def test_hk_fetch_routes_uses_origin_by_consignment_when_accepted(tmp_path):
    client = _Client(lambda p, n: _ok_any(p))
    facts, cov, basis = hk_idds.fetch_routes("03019210", "2024-01", "2024-02", tmp_path, client=client,
                                             sleep=lambda s: None, log=lambda m: None)
    assert basis == "origin_consignment" and len(client.calls) == 1
    assert set(facts["partner"]) == {"CAN"} and set(facts["origin"]) == {"USA"} and len(facts) == 2
    assert sorted(cov["period"]) == ["2024-01", "2024-02"]


def test_hk_fetch_routes_falls_back_to_consignment(tmp_path):
    def responder(p, n):
        return _fail("Invalid parameter combination") if ("co" in p and "cc" in p) else _ok_any(p)
    client = _Client(responder)
    facts, cov, basis = hk_idds.fetch_routes("03019210", "2023-11", "2024-02", tmp_path, client=client,
                                             sleep=lambda s: None, log=lambda m: None)
    assert basis == "consignment" and set(facts["partner_basis"]) == {"consignment"} and set(facts["partner"]) == {"CAN"}
    assert facts["origin"].isna().all()
    # 組合せの照会：期間全体で1回、年ごとに分けた最初の年で1回失敗し、積出国別で1回照会する
    assert len(client.calls) == 3


def test_hk_fetch_routes_falls_back_when_consignment_missing(tmp_path):
    def responder(p, n):
        q = {k: v for k, v in p.items() if not (k in ("cc", "ccclass") and "co" in p)}  # 積出国の条件を無視する応答
        return _ok_any(q)
    client = _Client(responder)
    facts, cov, basis = hk_idds.fetch_routes("03019210", "2024-01", "2024-01", tmp_path, client=client,
                                             sleep=lambda s: None, log=lambda m: None)
    assert basis == "consignment" and set(facts["partner"]) == {"CAN"} and len(client.calls) == 2


def _ok_by_origin(params):
    """原産国を1つに絞った照会への偽の応答。積出国は CA と US の2か国とする。"""
    s, e = params["period"].split(",")
    ds = []
    for p in pd.period_range(f"{s[:4]}-{s[4:]}", f"{e[:4]}-{e[4:]}", freq="M"):
        for cc, q in (("CA", "30"), ("US", "70")):
            for sv, fig in (("QCm", q), ("VCm", str(int(q) * 10))):
                ds.append({"period": p.strftime("%Y%m"), "co": params["co"], "coDescEN": params["co"], "cc": cc, "ccDescEN": cc,
                           "code": params["code"], "sv": sv, "figure": fig, "unitEN": "KILOGRAM" if sv == "QCm" else "HK$ '000"})
    return {"header": {"status": {"code": 0, "name": "Success"}}, "dataSet": ds}


def test_hk_fetch_routes_by_origin(tmp_path):
    client = _Client(lambda p, n: _ok_by_origin(p))
    facts, cov = hk_idds.fetch_routes_by_origin("03019210", "2024-01", "2024-02", tmp_path, ["HT", "us"], client=client,
                                                sleep=lambda s: None, log=lambda m: None)
    assert [c["co"] for c in client.calls] == ["HT", "US"] and all(c["cc"] == "ALL" for c in client.calls)
    df = validate_facts(facts)
    assert set(df["origin"]) == {"HTI", "USA"} and set(df["partner"]) == {"CAN", "USA"} and len(df) == 8
    r = df[df["period"] == "2024-01"].set_index(["origin", "partner"])
    assert r.loc[("HTI", "USA"), "quantity"] == 70 and r.loc[("HTI", "CAN"), "value"] == 300
    assert set(cov["origin"]) == {"HTI", "USA"}


def test_hk_fetch_routes_by_origin_stops_without_splitting(tmp_path):
    client = _Client(lambda p, n: _fail("By CO and by CC classifications are invalid for Imports trade type"))
    with pytest.raises(hk_idds.QueryRejected):
        hk_idds.fetch_routes_by_origin("03019210", "2015-01", "2026-10", tmp_path, ["HT", "US"], client=client,
                                       sleep=lambda s: None, log=lambda m: None)
    assert len(client.calls) == 1  # 分類の組合せの誤りでは、年ごとに分けず、次の原産国にも進まない


def test_hk_fetch_treats_no_record_found_as_zero_rows(tmp_path):
    """記録が1件もない流れ（「No record found」）は、誤りではなく0件として扱い、取得の範囲に含め、再実行では再利用すること。"""
    def responder(p, n):
        return _fail("No record found") if p["ttype"] == "2" else _ok(p)
    client = _Client(responder)
    facts, cov = hk_idds.fetch("03019290", "2015-01", "2016-02", tmp_path, flows=("import", "domestic_export", "re_export"),
                               client=client, sleep=lambda s: None, log=lambda m: None)
    assert len(client.calls) == 3  # 地場輸出も年ごとに分けず、1回で終える
    assert set(facts["flow"]) == {"import", "re_export"}
    exp = cov[cov["flow_family"] == "export"]
    assert len(exp) == 14  # 地場輸出（記録なし）と再輸出の月は、どちらも取得の範囲に入る
    again = _Client(lambda p, n: (_ for _ in ()).throw(AssertionError("API should not be called again")))
    f2, c2 = hk_idds.fetch("03019290", "2015-01", "2016-02", tmp_path, flows=("import", "domestic_export", "re_export"),
                           client=again, sleep=lambda s: None, log=lambda m: None)
    assert len(f2) == len(facts) and len(again.calls) == 0
