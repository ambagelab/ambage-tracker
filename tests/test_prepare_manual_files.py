"""手作業で入手したファイルの抜き出し（scripts/prepare_manual_files.py）を、小さな試験用のファイルで確かめる。"""

import importlib.util
import zipfile
from pathlib import Path

import pandas as pd
import pytest

from ambage_tracker.connectors import manual_file

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("prepare_manual_files", ROOT / "scripts" / "prepare_manual_files.py")
pmf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pmf)

TOT_HEAD = "YearMonth/AnnéeMois,HS8,Country/Pays,State/État,Value/Valeur,Quantity/Quantité,Unit of Measure/Unité de Mesure"
DOM_HEAD = ("YearMonth/AnnéeMois,HS8,Country/Pays,Province,State/État,Value/Valeur,Quantity/Quantité,"
            "Unit of Measure/Unité de Mesure")


def _zip(path, inner, head, rows):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(inner, "\n".join([head, *rows]) + "\n")
    return path


def _cimt_pair(tmp_path, tot_rows, dom_rows):
    tot = _zip(tmp_path / "CIMT-CICM_Tot_Exp_2025.zip", "CIMT-CICM_Tot_Exp_2025/ODPFN017_202512N.csv", TOT_HEAD, tot_rows)
    dom = _zip(tmp_path / "CIMT-CICM_Dom_Exp_2025.zip", "CIMT-CICM_Dom_Exp_2025/ODPFN016_202512N.csv", DOM_HEAD, dom_rows)
    return tot, dom


def test_ca_cimt_splits_domestic_and_re_exports(tmp_path):
    tot, dom = _cimt_pair(tmp_path, [
        '"202501","03019210","HK",,1000,10,"KGM"',
        '"202501","03019210","US","ME",300,5,"KGM"',   # 米国は州ごとの行を合計する
        '"202501","03019210","US","NY",200,5,"KGM"',
        '"202501","01012100","US","FL",999,1,"NMB"',   # 他の品目は除く
        '"202502","03019290","BE",,50,2,"KGM"',
    ], [
        '"202501","03019210","HK","NS",,400,4,"KGM"',  # カナダの州ごとの行も合計する
        '"202501","03019210","HK","NB",,100,1,"KGM"',
        '"202501","03019210","US","NS","ME",500,10,"KGM"',
        '"202502","03019290","BE","NS",,50,2,"KGM"',
    ])
    pmf.ca_cimt(tot, dom, tmp_path / "out", "030192")
    out = tmp_path / "out" / "ca_exports_2025_030192.csv"
    assert out.read_bytes().splitlines(keepends=True)[0].endswith(b"\r\n")
    assert out.read_text(encoding="utf-8").splitlines() == [
        "period,hs8,country,flow,value_cad,quantity,unit",
        "202501,03019210,HK,domestic_export,500,5.0,KGM",
        "202501,03019210,HK,re_export,500,5.0,KGM",
        "202501,03019210,US,domestic_export,500,10.0,KGM",  # 再輸出が0の行は書かない
        "202502,03019290,BE,domestic_export,50,2.0,KGM",
    ]
    facts, _, unmapped = manual_file.import_file(out, manual_file.load_mapping(ROOT / "config/imports/ca_cimt.yaml"),
                                                 tmp_path / "data")
    assert not unmapped
    hk = facts[facts["partner"] == "HKG"].set_index("flow")
    assert hk.loc["re_export", "value"] == 500 and hk.loc["domestic_export", "quantity"] == 5


def test_ca_cimt_stops_on_negative_difference(tmp_path):
    tot, dom = _cimt_pair(tmp_path, ['"202501","03019210","HK",,100,1,"KGM"'],
                          ['"202501","03019210","HK","NS",,200,2,"KGM"'])
    with pytest.raises(SystemExit):
        pmf.ca_cimt(tot, dom, tmp_path / "out", "030192")


def test_jp_estat_keeps_header_and_commodity_rows(tmp_path):
    fixture = (ROOT / "tests/fixtures/jp_estat_import_2025_030192.csv").read_text(encoding="utf-8-sig").splitlines()
    other = fixture[1].replace("'030192100'", "'010121000'")  # 他の品目の行
    src = tmp_path / "ik-100h2025i001.csv"
    src.write_text("\r\n".join([fixture[0], other, *fixture[1:], other]) + "\r\n", encoding="utf-8")
    pmf.jp_estat([src], tmp_path / "out", "030192")
    out = tmp_path / "out" / "jp_import_2025_030192.csv"
    assert out.read_text(encoding="utf-8").splitlines() == fixture
    mapping = manual_file.load_mapping(ROOT / "config/imports/jp_customs.yaml")
    whole, _, _ = manual_file.import_file(src, mapping, tmp_path / "d1")  # 抜き出す前のファイルも、そのまま取り込める
    part, _, _ = manual_file.import_file(out, mapping, tmp_path / "d2")
    cols = ["partner", "flow", "period", "national_code", "quantity", "value"]
    pd.testing.assert_frame_equal(whole[cols].reset_index(drop=True), part[cols].reset_index(drop=True))
