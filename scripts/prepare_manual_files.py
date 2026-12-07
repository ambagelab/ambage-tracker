# 手作業で入手したファイルから、品目の行を抜き出し、ambage import-file で取り込む形に整える（標準ライブラリだけで動く）
# 使い方：
#   python scripts/prepare_manual_files.py ca-cimt <CIMT-CICM_Tot_Exp_YYYY.zip> <CIMT-CICM_Dom_Exp_YYYY.zip> <出力のフォルダ>
#     → <出力のフォルダ>/ca_exports_YYYY_030192.csv（config/imports/ca_cimt.yaml で取り込む）
#   python scripts/prepare_manual_files.py jp-estat <e-Stat の品別国別表の CSV> [<CSV> ...] <出力のフォルダ>
#     → <出力のフォルダ>/jp_import_YYYY_030192.csv 又は jp_export_YYYY_030192.csv（config/imports/jp_customs.yaml で取り込む）
# 品目は既定で HS 0301.92（生きたウナギ）。他の品目には --prefix を指定する。
#
# カナダ：輸出の合計（Total Exports、ODPFN017）と国内産の輸出（Domestic Exports、ODPFN016）の HS8 の表から、品目の行を
#   月・品目・相手国ごとに合計し（米国の州、カナダの州の内訳を合計する）、再輸出＝合計−国内産として、国内産の輸出
#   （domestic_export）と再輸出（re_export）の行にする。金額も数量も0の行は書かない。負の差があれば止まる。
# 日本：見出しの行と、HS の列が品目の符号で始まる行を、元の文字列のまま残す。輸出入の区分（1＝輸出、2＝輸入）と年は
#   ファイルの中身から読み取り、出力の名前に使う。
import argparse
import csv
import io
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path


def _cimt_sums(zip_path: Path, file_code: str, prefix: str):
    """一括ファイルの HS8 の表から、prefix で始まる行を（月, HS8, 相手国）ごとに合計する。"""
    with zipfile.ZipFile(zip_path) as zf:
        names = [n for n in zf.namelist() if re.search(rf"(^|/){file_code}_\d{{6}}N\.csv$", n)]
        if len(names) != 1:
            sys.exit(f"[停止] {zip_path.name}：{file_code} の表が {len(names)} 個ある")
        sums = defaultdict(lambda: [0, 0.0, set()])
        with zf.open(names[0]) as fh:
            rows = csv.reader(io.TextIOWrapper(fh, encoding="utf-8-sig", newline=""))
            head = [h.split("/")[0].strip() for h in next(rows)]
            ix = {k: head.index(k) for k in ("YearMonth", "HS8", "Country", "Value", "Quantity", "Unit of Measure")}
            for r in rows:
                if not r[ix["HS8"]].startswith(prefix):
                    continue
                s = sums[(r[ix["YearMonth"]], r[ix["HS8"]], r[ix["Country"]])]
                s[0] += int(r[ix["Value"]] or 0)
                s[1] += float(r[ix["Quantity"]] or 0)
                s[2].add(r[ix["Unit of Measure"]])
    return names[0], sums


def ca_cimt(total_zip: Path, domestic_zip: Path, out_dir: Path, prefix: str) -> None:
    t_name, tot = _cimt_sums(total_zip, "ODPFN017", prefix)
    d_name, dom = _cimt_sums(domestic_zip, "ODPFN016", prefix)
    years = {k[0][:4] for k in tot} | {k[0][:4] for k in dom}
    if len(years) != 1:
        sys.exit(f"[停止] 年が1つに定まらない：{sorted(years)}")
    year = years.pop()
    out, negative = [], []
    for key in sorted(set(tot) | set(dom)):
        tv, tq, tu = tot.get(key, (0, 0.0, set()))
        dv, dq, du = dom.get(key, (0, 0.0, set()))
        units = tu | du
        if len(units) != 1:
            sys.exit(f"[停止] 数量の単位が1つに定まらない：{key} {sorted(units)}")
        unit = units.pop()
        rv, rq = tv - dv, tq - dq
        if rv < 0 or rq < 0:
            negative.append((*key, rv, rq))
        for flow, v, q in (("domestic_export", dv, dq), ("re_export", rv, rq)):
            if v != 0 or q != 0:
                out.append([key[0], key[1], key[2], flow, v, repr(float(q)), unit])
    if negative:
        sys.exit("[停止] 国内産の輸出が合計を上回る行がある（再輸出が負になる）：" + "; ".join(map(str, negative)))
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"ca_exports_{year}_{prefix}.csv"
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)  # 行の終わりは CRLF（csv の既定。公開調査1で取り込んだファイルと同じ）
        w.writerow(["period", "hs8", "country", "flow", "value_cad", "quantity", "unit"])
        w.writerows(out)
    print(f"{len(out)} 行を書き出しました：{path}（元の表：{t_name}、{d_name}）")


def jp_estat(files: list[Path], out_dir: Path, prefix: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for f in files:
        lines = f.read_text(encoding="utf-8-sig").splitlines()
        head = next(csv.reader([lines[0]]))
        i_flow, i_year, i_hs = head.index("Exp or Imp"), head.index("Year"), head.index("HS")
        rows = [(next(csv.reader([line])), line) for line in lines[1:] if line.strip()]
        flows = {r[i_flow].strip() for r, _ in rows}
        years = {r[i_year].strip()[:4] for r, _ in rows}
        if len(flows) != 1 or len(years) != 1:
            sys.exit(f"[停止] {f.name}：輸出入の区分か年が1つに定まらない（{sorted(flows)}、{sorted(years)}）")
        flow = {"1": "export", "2": "import"}[flows.pop()]
        keep = [line for r, line in rows if r[i_hs].strip().strip("'").startswith(prefix)]
        path = out_dir / f"jp_{flow}_{years.pop()}_{prefix}.csv"
        path.write_text("\n".join([lines[0], *keep]) + "\n", encoding="utf-8")
        print(f"{len(keep)} 行を書き出しました：{path}（元のファイル：{f.name}）")


def main() -> None:
    ap = argparse.ArgumentParser(description="手作業で入手したファイルから品目の行を抜き出す")
    ap.add_argument("--prefix", default="030192", help="品目の符号の先頭（既定：030192）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("ca-cimt", help="カナダの一括ファイル（Tot と Dom の zip）から")
    c.add_argument("total_zip", type=Path)
    c.add_argument("domestic_zip", type=Path)
    c.add_argument("out_dir", type=Path)
    j = sub.add_parser("jp-estat", help="e-Stat の品別国別表の CSV から")
    j.add_argument("paths", type=Path, nargs="+", help="CSV（1つ以上）と、最後に出力のフォルダ")
    a = ap.parse_args()
    if a.cmd == "ca-cimt":
        ca_cimt(a.total_zip, a.domestic_zip, a.out_dir, a.prefix)
    else:
        if len(a.paths) < 2:
            ap.error("CSV と出力のフォルダを指定してください")
        jp_estat(a.paths[:-1], a.paths[-1], a.prefix)


if __name__ == "__main__":
    main()
