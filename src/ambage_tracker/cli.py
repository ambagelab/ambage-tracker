"""コマンドライン：ambage <命令>。

  ambage check                         設定ファイルを検証し、未確認の項目を示す
  ambage fetch-hk --code 03019210 ...  香港の統計を API から取得する
  ambage fetch-hk-annual --code 03019210 --start-year 2015 --end-year 2025  香港の年の合計（年の累計）を取得する
  ambage fetch-hk-routes --code 03019210 --start 2015-01 --end 2026-10    香港の輸入を積出国別に取得する
  ambage fetch-us --code 0301920000 …  米国の統計を API から取得する（CENSUS_API_KEY が必要）
  ambage import-file --mapping … --file …  手作業で入手したファイルを取り込む
  ambage build                         取得・取り込みの結果を統合する
  ambage analyze --study eel_2026      分析し、outputs/<調査ID>/ に書き出す
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from .config import load_project
from .pipeline import build_warehouse, run_study, write_staging

app = typer.Typer(add_completion=False, help="Ambage Lab 貿易統計トラッカー（品目は設定ファイルで差し替える）")


@app.command()
def check(root: Path = typer.Option(Path("."), help="プロジェクトのルート（config/ がある場所）")):
    """設定ファイルを検証し、品目コードの対応と未確認の項目を一覧にする。"""
    p = load_project(root / "config")
    typer.echo(f"報告国 {len(p.reporters)}・品目 {len(p.commodities)}・調査 {len(p.studies)} を読み込みました。")
    for c in p.commodities.values():
        typer.echo(f"\n[品目] {c.id}（{c.name_ja}）")
        for rep, flows in c.codes.items():
            for flow, ms in flows.items():
                for m in ms:
                    mark = "確認済" if m.verified else "未確認"
                    span = f" {m.valid_from or ''}〜{m.valid_to or ''}" if (m.valid_from or m.valid_to) else ""
                    typer.echo(f"  {rep} {flow:16s} {m.scheme:10s} {','.join(m.codes):12s} {m.precision}/{m.separation} {mark}{span}")
    for r in p.reporters.values():
        for item in r.unverified:
            typer.echo(f"[未確認] {r.iso3}：{item}")


@app.command("fetch-hk")
def fetch_hk(
    code: str = typer.Option(..., help="HKHS コード（例：03019210）"),
    start: str = typer.Option(..., help="開始月 YYYY-MM"),
    end: str = typer.Option(..., help="終了月 YYYY-MM"),
    data: Path = typer.Option(Path("data"), help="データの保存先"),
    flows: str = typer.Option("import,domestic_export,re_export", help="取得する流れ（カンマ区切り）"),
    max_wait: int = typer.Option(900, help="利用の上限に達したときに待つ時間の合計の上限（秒）"),
):
    """香港 政府統計処 Trade-IDDS API から取得する。"""
    from .connectors import hk_idds

    typer.echo(f"香港の統計を取得します（{code}、{start}〜{end}）。利用の上限に達した場合は、自動で待って再試行します。")
    import httpx

    try:
        facts, cov = hk_idds.fetch(code, start, end, data, flows=tuple(flows.split(",")), log=typer.echo, max_wait=max_wait)
    except KeyboardInterrupt:
        typer.echo("\n[中断] 取得を止めました。取得済みの分は保存されており、同じ命令を再実行すれば続きから取得します。")
        raise typer.Exit(code=1)
    except hk_idds.FetchError as e:
        typer.echo(f"[停止] {e}")
        raise typer.Exit(code=1)
    except httpx.HTTPError as e:
        typer.echo(f"[停止] 通信の誤り：{type(e).__name__}：{e}")
        typer.echo("時間をおいて同じ命令を再実行してください（取得済みの分は再利用されます）。")
        raise typer.Exit(code=1)
    path = write_staging(facts, cov, data, f"hk_{code}_{start}_{end}")
    last = cov["period"].max() if not cov.empty else "なし"
    typer.echo(f"{len(facts)} 行を保存しました（取得の範囲の最後の月：{last}）：{path}")


def _hk_run(fn):
    """香港の取得を実行し、共通の誤り（中断・利用の上限・照会の誤り・通信）を利用者向けに表示する。"""
    import httpx

    from .connectors import hk_idds

    try:
        return fn()
    except KeyboardInterrupt:
        typer.echo("\n[中断] 取得を止めました。取得済みの分は保存されており、同じ命令を再実行すれば続きから取得します。")
        raise typer.Exit(code=1)
    except hk_idds.FetchError as e:
        typer.echo(f"[停止] {e}")
        raise typer.Exit(code=1)
    except httpx.HTTPError as e:
        typer.echo(f"[停止] 通信の誤り：{type(e).__name__}：{e}")
        typer.echo("時間をおいて同じ命令を再実行してください（取得済みの分は再利用されます）。")
        raise typer.Exit(code=1)


@app.command("fetch-hk-annual")
def fetch_hk_annual(
    code: str = typer.Option(..., help="HKHS コード（例：03019210）"),
    start_year: int = typer.Option(..., help="開始年 YYYY"),
    end_year: int = typer.Option(..., help="終了年 YYYY（未公表の年は自動で除く）"),
    ytd_through: Optional[str] = typer.Option(None, help="年の途中の累計の最後の月 YYYY-MM（例：2026-10。カンマ区切りで複数も可）。未公表なら遡る"),
    import_basis: str = typer.Option("origin", help="輸入の相手国の基準：origin（原産国別。既定）、consignment（積出国別。輸入だけを取得する）"),
    data: Path = typer.Option(Path("data"), help="データの保存先"),
    flows: str = typer.Option("import,domestic_export,re_export", help="取得する流れ（カンマ区切り）"),
    max_wait: int = typer.Option(900, help="利用の上限に達したときに待つ時間の合計の上限（秒）"),
):
    """香港の年の合計（年の累計。後の修正を含む）を取得し、data/supplementary/ に保存する（統合の対象外）。"""
    from .connectors import hk_idds
    from .pipeline import write_supplementary
    from .schema import YEAR_RE

    extra = f"、{ytd_through} までの累計" if ytd_through else ""
    if import_basis not in ("origin", "consignment"):
        typer.echo("[停止] --import-basis は origin 又は consignment としてください。")
        raise typer.Exit(code=1)
    label = "、積出国別の輸入" if import_basis == "consignment" else ""
    typer.echo(f"香港の年の合計を取得します（{code}、{start_year}〜{end_year}{extra}{label}）。")
    facts, cov = _hk_run(lambda: hk_idds.fetch_annual(code, start_year, end_year, data, flows=tuple(flows.split(",")),
                                                      ytd_through=ytd_through, log=typer.echo, max_wait=max_wait,
                                                      import_basis=import_basis))
    stem = "hk_annual_consignment" if import_basis == "consignment" else "hk_annual"
    path = write_supplementary(facts, cov, data, f"{stem}_{code}_{start_year}_{end_year}", period_re=YEAR_RE)
    if facts.empty:
        typer.echo(f"行がありませんでした：{path}")
        return
    ann, ytd = facts[facts["statistic"] == "annual"], facts[facts["statistic"] == "ytd"]
    years = f"{ann['period'].min()}〜{ann['period'].max()}" if not ann.empty else "なし"
    through = ytd["through_month"].max() if not ytd.empty else "なし"
    typer.echo(f"{len(facts)} 行を保存しました（年の合計：{years}、年の途中の累計の最後の月：{through}）：{path}")
    typer.echo("この表は統合（build）には入りません（年の合計の確認に使います）。")


@app.command("fetch-hk-routes")
def fetch_hk_routes(
    code: str = typer.Option(..., help="HKHS コード（例：03019210）"),
    start: str = typer.Option(..., help="開始月 YYYY-MM"),
    end: str = typer.Option(..., help="終了月 YYYY-MM"),
    basis: str = typer.Option("consignment", help="consignment（積出国別。既定）、auto（原産国×積出国を試し、受け付けられなければ積出国別。2026年12月1日の時点では受け付けられない）"),
    origins: Optional[str] = typer.Option(None, help="原産国を絞って積出国別に取る場合の国コード（カンマ区切り）。2026年12月1日の時点では API が受け付けない"),
    data: Path = typer.Option(Path("data"), help="データの保存先"),
    max_wait: int = typer.Option(900, help="利用の上限に達したときに待つ時間の合計の上限（秒）"),
):
    """香港の輸入を積出国別に取得し、data/supplementary/ に保存する（原産国別の行と二重に数えないよう、統合の対象外）。"""
    from .connectors import hk_idds
    from .pipeline import write_supplementary

    if origins:
        typer.echo(f"香港の輸入を、原産国ごとに積出国別に取得します（{code}、{start}〜{end}、原産国：{origins}）。")
        facts, cov = _hk_run(lambda: hk_idds.fetch_routes_by_origin(code, start, end, data, origins.split(","), log=typer.echo,
                                                                    max_wait=max_wait))
        path = write_supplementary(facts, cov, data, f"hk_import_routes_by_origin_{code}_{start}_{end}")
        last = cov["period"].max() if not cov.empty else "なし"
        typer.echo(f"{len(facts)} 行を保存しました（原産国ごとの積出国別、取得の範囲の最後の月：{last}）：{path}")
        typer.echo("この表は統合（build）には入りません（経路の確認に使います）。")
        return
    typer.echo(f"香港の輸入を積出国別に取得します（{code}、{start}〜{end}）。")
    facts, cov, used = _hk_run(lambda: hk_idds.fetch_routes(code, start, end, data, basis=basis, log=typer.echo, max_wait=max_wait))
    path = write_supplementary(facts, cov, data, f"hk_import_routes_{code}_{start}_{end}")
    label = {"origin_consignment": "原産国×積出国", "consignment": "積出国別"}[used]
    last = cov["period"].max() if not cov.empty else "なし"
    typer.echo(f"{len(facts)} 行を保存しました（{label}、取得の範囲の最後の月：{last}）：{path}")
    typer.echo("この表は統合（build）には入りません（経路の確認に使います）。")


@app.command("fetch-us")
def fetch_us(
    code: str = typer.Option(..., help="Schedule B コード（10桁、例：0301920000）"),
    start: str = typer.Option(..., help="開始月 YYYY-MM"),
    end: str = typer.Option(..., help="終了月 YYYY-MM"),
    data: Path = typer.Option(Path("data"), help="データの保存先"),
):
    """米国 Census Bureau の API から輸出を取得する（環境変数 CENSUS_API_KEY が必要）。"""
    import os

    from .connectors import us_census

    key = os.environ.get("CENSUS_API_KEY", "")
    typer.echo(f"米国の統計を取得します（{code}、{start}〜{end}）。")
    try:
        facts, cov = us_census.fetch(code, start, end, data)
    except Exception as e:  # 表示にキーが含まれないよう伏せる
        msg = f"{type(e).__name__}：{e}"
        typer.echo("[停止] " + (msg.replace(key, "REDACTED") if key else msg))
        raise typer.Exit(code=1)
    path = write_staging(facts, cov, data, f"us_{code}_{start}_{end}")
    last = cov["period"].max() if not cov.empty else "なし"
    typer.echo(f"{len(facts)} 行を保存しました（取得の範囲の最後の月：{last}）：{path}")


@app.command("import-file")
def import_file_cmd(
    mapping: Path = typer.Option(..., help="取り込み定義（config/imports/*.yaml）"),
    file: Path = typer.Option(..., help="ダウンロードしたファイル（CSV・Excel）"),
    data: Path = typer.Option(Path("data"), help="データの保存先"),
    period_from: Optional[str] = typer.Option(None, help="取得済みとみなす最初の月 YYYY-MM"),
    period_to: Optional[str] = typer.Option(None, help="取得済みとみなす最後の月 YYYY-MM"),
):
    """手作業で入手したファイルを取り込む。"""
    from .connectors import manual_file

    m = manual_file.load_mapping(mapping)
    facts, cov, unmapped = manual_file.import_file(file, m, data, period_from, period_to)
    path = write_staging(facts, cov, data, f"{m.source_id}_{file.stem}")
    typer.echo(f"{len(facts)} 行を保存しました：{path}")
    if facts.attrs.get("rows_dropped"):
        typer.echo(f"[注記] データでない行（表題・注記など）を {facts.attrs['rows_dropped']} 行除きました（keep_rows_matching）")
    if unmapped:
        typer.echo(f"[警告] 国名の対応がない相手国（partner_map に追加する）：{', '.join(unmapped)}")


@app.command()
def build(data: Path = typer.Option(Path("data"), help="データの保存先")):
    """取得・取り込みの結果（data/staging）を統合し、重複を除く。"""
    facts, cov = build_warehouse(data)
    typer.echo(f"統合しました：{len(facts)} 行、取得範囲 {len(cov)} 件")


@app.command()
def analyze(
    study: str = typer.Option(..., help="調査ID（config/studies/*.yaml の id）"),
    root: Path = typer.Option(Path("."), help="プロジェクトのルート"),
    data: Path = typer.Option(Path("data"), help="データの保存先"),
    out: Path = typer.Option(Path("outputs"), help="出力先"),
):
    """分析し、outputs/<調査ID>/ に CSV と Excel を書き出す。"""
    project = load_project(root / "config")
    res = run_study(project, study, data, out, root)
    v = res["validation"]
    typer.echo(f"出力しました：{out / study}")
    if not v.empty:
        typer.echo(v[["id", "status", "actual", "expected", "expected_min", "months_covered", "months_expected"]].to_string(index=False))
    f = res["flags"]
    if not f.empty:
        typer.echo("\n検出：" + "、".join(f"{k} {n}件" for k, n in f.groupby(["rule_id", "severity"]).size().items()))


if __name__ == "__main__":
    app()
