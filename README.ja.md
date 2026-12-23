# ambage-tracker

[English](README.md)

ambage-tracker は、公的な貿易統計を取得し又は取り込み、共通の表に変換して、貿易の相手国どうしの記録を突き合わせるコマンドラインのツールである（Python で作成）。品目に固有の知識（各国の品目コードとその有効な期間、単価の閾値など）は設定ファイルに置いているため、別の品目を調べる場合も、コードを変えずに設定を加えることで対応できる。

このツールは、Ambage Lab の公開調査 No. 1 のために作成した。版 0.1.1 は、報告書の第1.1版に用いた。

> Ambage Lab（2026）「「香港原産」のシラスウナギ――日本・香港・北米の貿易統計の突き合わせ」第1.1版。Zenodo。https://doi.org/10.5281/zenodo.25520156

報告書は、Ambage Lab のウェブサイトでも[日本語](https://ambagelab.com/ja/investigations/hong-kong-origin-glass-eels/)と[英語](https://ambagelab.com/investigations/hong-kong-origin-glass-eels/)で公開している。Zenodo の記録には、取得したファイルのマニフェストと、各図表のデータも収めている。版 0.1.0 は、報告書の第1.0版（https://doi.org/10.5281/zenodo.24906202）に用いた。

## ツールの働き

- 香港の貿易統計を政府統計処の Trade-IDDS の API から、米国の輸出統計を国勢調査局の International Trade API から取得する。
- 手作業でダウンロードしたファイルを取り込む。対象は、日本の財務省「貿易統計」（e-Stat の CSV ファイル）と、カナダ統計局の Canadian International Merchandise Trade（CIMT）のデータ（年ごとの一括ファイルと、CIMT ウェブアプリケーションのファイル）である。
- 取得し又は取り込んだファイルは全てそのまま保存し、取得の日時、出所、大きさ、SHA-256 のハッシュ値及び利用条件をマニフェスト（`data/raw/manifest.jsonl`）に記録する。
- 各統計を共通の表に変換する。この表は、報告国、相手国、相手国の基準（原産国、積出国又は仕向国）、流れ、月及び各国の品目コードの組合せごとに1行とする。
- 輸出国の記録と輸入国の記録を突き合わせ、結果を公表値と照合し、追加の調査のために食い違いを一覧にする。

二つの統計の食い違いは、それだけでは違法な取引の証拠にならない。定義、時期、金額の評価及び分類の違いや、記録の誤りによっても、食い違いは生じる。

## 必要なもの

- Python 3.10 以降
- [uv](https://docs.astral.sh/uv/)（`uv.lock` に記録した版の依存関係を導入する）
- 米国の統計を取得する場合に限り、国勢調査局の API キー（無料で申請できる。[Census Data API User Guide](https://www.census.gov/data/developers/guidance/api-user-guide.API_Key.html) を参照）

## 導入と試験

```sh
git clone https://github.com/ambagelab/ambage-tracker.git
cd ambage-tracker
uv sync --frozen --extra dev
uv run ambage check   # 設定ファイルを検証し、未確認の項目を一覧にする
uv run pytest         # 試験は tests/fixtures の小さな抜き出しを使い、ネットワークに接続しない
```

## 公開調査 No. 1 の再現

以下の命令は、リポジトリのフォルダで bash 又は zsh から実行する。報告書で用いた統計を取得し、その図表を再現する。報告書は2026年11月30日、12月1日及び12月22日（日本時間）に取得した統計を用いており、後に取得した統計には改訂が含まれることがある。2026年12月7日に、新しく用意した環境で版 0.1.0 により手順2〜4を実行し、報告書の第1.0版の全ての図表のデータがそのまま再現されることを確認した。2026年12月22日には、版 0.1.1 により手順4を実行し、第1.1版についても同じことを確認した。

### 1. API で取得できる統計

```sh
# 香港：キーは不要。利用の上限に達した場合は、ツールが待ってから再試行する。
uv run ambage fetch-hk --code 03019210 --start 2015-01 --end 2026-10
uv run ambage fetch-hk --code 03019290 --start 2015-01 --end 2026-10
uv run ambage fetch-hk-annual --code 03019210 --start-year 2015 --end-year 2025 --ytd-through 2026-09,2026-10
uv run ambage fetch-hk-annual --code 03019210 --start-year 2015 --end-year 2025 --ytd-through 2026-09 --import-basis consignment
uv run ambage fetch-hk-routes --code 03019210 --start 2015-01 --end 2026-10
uv run ambage fetch-hk-routes --code 03019290 --start 2015-01 --end 2026-10

# 米国：キーは環境変数から読み込む。ツールは、記録する URL と条件の中のキーを
# 「REDACTED」に置き換える。
export CENSUS_API_KEY="取得したキー"
uv run ambage fetch-us --code 0301920000 --start 2015-01 --end 2026-10
```

### 2. 手作業でダウンロードするファイル

日本とカナダはこれらの統計をファイルで公表しており、ファイルはウェブブラウザでダウンロードする。ダウンロードしたファイルから `scripts/prepare_manual_files.py` が品目 0301.92 の行を抜き出し、`ambage import-file` がそれを取り込む。

**日本（財務省「貿易統計」）。** ファイルは、e-Stat の「普通貿易統計 > 貿易統計_全国分 > 月次 > 品別国別表 > 輸出／輸入」にある。2015〜2025年は各年の12月分（1〜12月）の「１部 01-05類」（第3類を含む）を、2026年は10月分をダウンロードする。報告書で用いた各ファイルの識別子（statInfId）と SHA-256 のハッシュ値は、Zenodo の記録のマニフェストに載せている。

```sh
mkdir -p data/manual/jp_customs
uv run python scripts/prepare_manual_files.py jp-estat <ダウンロードした CSV ファイル> data/manual/jp_customs
for y in {2015..2025}; do for flow in import export; do
  uv run ambage import-file --mapping config/imports/jp_customs.yaml \
    --file data/manual/jp_customs/jp_${flow}_${y}_030192.csv --period-from ${y}-01 --period-to ${y}-12
done; done
for flow in import export; do
  uv run ambage import-file --mapping config/imports/jp_customs.yaml \
    --file data/manual/jp_customs/jp_${flow}_2026_030192.csv --period-from 2026-01 --period-to 2026-10
done
```

**カナダ（カナダ統計局、CIMT）。**

- 2023〜2026年は、輸出の合計と国内産の輸出の年ごとの一括ファイル（`CIMT-CICM_Tot_Exp_YYYY.zip` と `CIMT-CICM_Dom_Exp_YYYY.zip`。例えば https://www150.statcan.gc.ca/n1/pub/71-607-x/2021004/zip/CIMT-CICM_Tot_Exp_2023.zip ）を `data/manual/ca_cimt/` にダウンロードする。`prepare_manual_files.py` は、品目 0301.92 の行を月、品目及び仕向国ごとに合計し、輸出の合計から国内産の輸出を引いて再輸出を求める。報告書で用いた一括ファイルの SHA-256 のハッシュ値は、Zenodo の記録のマニフェストに載せている。
- 2015〜2024年は、[CIMT ウェブアプリケーション](https://www150.statcan.gc.ca/n1/pub/71-607-x/71-607-x2021004-eng.htm)の「Exports」から「Data extraction」に進んで品目 0301.92.00 の輸出の合計をダウンロードし（設定は `config/imports/ca_cimt_webapp.yaml` の冒頭に記した）、`data/manual/ca_cimt/cimt_webapp_total_exports_030192_2015-2024.csv` として保存する。2023年以降は一括ファイルで得られるため、取り込むのは2022年12月までとする。

```sh
for y in {2023..2026}; do
  uv run python scripts/prepare_manual_files.py ca-cimt \
    data/manual/ca_cimt/CIMT-CICM_Tot_Exp_${y}.zip data/manual/ca_cimt/CIMT-CICM_Dom_Exp_${y}.zip data/manual/ca_cimt
  uv run ambage import-file --mapping config/imports/ca_cimt.yaml \
    --file data/manual/ca_cimt/ca_exports_${y}_030192.csv
done
uv run ambage import-file --mapping config/imports/ca_cimt_webapp.yaml \
  --file data/manual/ca_cimt/cimt_webapp_total_exports_030192_2015-2024.csv --period-to 2022-12
```

### 3. 共通の表と分析

```sh
uv run ambage build
uv run ambage analyze --study eel_2026
```

結果は `outputs/eel_2026/` に CSV ファイルと Excel のブックとして書き出される。`validation.csv` は、結果を公表値と照合したもの（報告書の表2）である。

### 4. 図表

`scripts/` のスクリプトは、手順3の出力から報告書の図表を作り、それぞれの図表に示したデータを CSV ファイルとしても書き出す。図のスクリプトには matplotlib と japanize-matplotlib が必要であり、これらはツールの依存関係には含めていない。Python 3.12 以降では、japanize-matplotlib に setuptools も必要である。

```sh
py() { uv run --with matplotlib --with japanize-matplotlib --with setuptools python "$@"; }
mkdir -p figures
for s in us_hk_tables value_tables ca_hk_long hk_routes; do py scripts/eel_2026_$s.py . figures; done
py scripts/eel_2026_appendix_a_japan.py .   # 付録Aの日本原産の稚魚の数値を表示する
for lang in ja en; do
  for s in fig1_flow fig2_japan fig3_hk_inout fig4_value appfig1_quantity; do
    py scripts/eel_2026_$s.py . figures $lang
  done
  py scripts/eel_2026_fig5.py figures $lang
done
```

図のスクリプトは、`ja` で実行したときにデータのファイルを書き出す。ファイルの名前は日本語、列の名前は英語であり、各列の意味は Zenodo の記録の `columns_glossary.csv` に日英で記している。

## リポジトリの内容

| フォルダ | 内容 |
|---|---|
| `src/ambage_tracker/` | ツールの本体（出所ごとの取得と取り込み、共通の表、分析、コマンドライン） |
| `config/` | 報告国（`reporters.yaml`）、品目（`commodities/`）、調査（`studies/`）及びファイルの取り込みの定義（`imports/`）。確認した事項とその日付の注記を含む |
| `reference/` | 為替相場の年平均（米国連邦準備制度、G.5A）と、水産庁の参考の数値 |
| `scripts/` | 公開調査 No. 1 の図表のスクリプトと、手作業でダウンロードしたファイルのための `prepare_manual_files.py` |
| `tests/` | 自動試験。公的統計の小さな抜き出しを `tests/fixtures/` に置いている |

`data/` と `outputs/` のフォルダは、ツールを実行すると作られ、リポジトリには含まれない。

## 出所と利用条件

| 出所 | 入手の方法 | 利用条件 |
|---|---|---|
| 日本：財務省「貿易統計」 | e-Stat からダウンロードした CSV ファイル | 政府標準利用規約（第2.0版） |
| 香港：香港政府統計処、Trade-IDDS | API | DATA.GOV.HK の利用条件（Terms and Conditions） |
| カナダ：カナダ統計局、CIMT | 年ごとの一括ファイルと CIMT ウェブアプリケーション（手作業でダウンロード） | Statistics Canada Open Licence |
| 米国：米国国勢調査局 | International Trade API（キーが必要） | パブリックドメイン（米国政府の著作物） |
| 為替相場：米国連邦準備制度、G.5A | FRED の系列 AEXCAUS と AEXHKUS。`reference/fx_annual_fed_g5a.csv` に収録 | パブリックドメイン（出典の明示を依頼） |

カナダのデータは、Statistics Canada, Canadian International Merchandise Trade (CIMT), 2015–2026 を基に作成した（Adapted from Statistics Canada, Canadian International Merchandise Trade (CIMT), 2015–2026. This does not constitute an endorsement by Statistics Canada of this product.）。日本のデータは、財務省「貿易統計」（e-Stat）を Ambage Lab が加工して作成した。香港のデータは香港特別行政区政府 政府統計処のもので、DATA.GOV.HK を通じて提供されている。データの知的財産権は、香港特別行政区政府に属する。為替相場は米国連邦準備制度理事会のもので、セントルイス連邦準備銀行の FRED から取得した。このツールは米国国勢調査局のデータ API を利用しているが、同局の承認又は認証を受けたものではない（This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau.）。

`reference/jfa_eel_balance.csv` の数値は、水産庁（2026）「ウナギをめぐる状況と対策について」（令和8年7月）から引用したもので、結果の照合に用いている。

## 限界

- ツールは、各機関が公表している統計だけを用いる。ウェブサイトへのログインや、CAPTCHA などのセキュリティチェックの回避は行わない。API のないウェブサイトのファイルは、手作業でダウンロードする。
- 取得と取り込みの定義は、`config/` に注記した日付の時点での、各機関の API とファイルの形式に従っている。機関が変更を加えた場合は、設定やコードの変更が必要になることがある。
- 成魚も含む品目コードで記録された稚魚の数量は、単価から推計している。閾値は報告書の付録Bに記し、`config/commodities/anguilla_glass_eel.yaml` で設定している。
- 版 0.1.1 では、コメント、メッセージ及び設定の注記の多くが日本語である。英語の版は、後の版で用意する予定である。

## 変更の履歴

- **0.1.1**：`fetch-hk-annual` で、香港の輸入の年の累計を積出国別にも取得できるようにした（`--import-basis consignment`）。`--ytd-through` に複数の月を指定できるようにした。表4〜表8と図4のスクリプトを、香港の値に、いずれの基準でも年の累計（2026年は1〜9月）を用いるように改めた。報告書の付録Aの日本原産の稚魚の数値を表示するスクリプトを加えた。図5の題に、重さの比較であることを明記した。
- **0.1.0**：最初の版。

## ライセンス

- コードと設定は、MIT ライセンス（`LICENSE`）で公開する。
- `tests/fixtures/` の公的統計の抜き出しと `reference/` の数値は、それぞれの出所の利用条件に従う。
- 報告書、マニフェスト及び各図表のデータは、Zenodo で、クリエイティブ・コモンズ 表示 4.0 国際（CC BY 4.0）により公開している。

## 引用

引用の際は、冒頭に記した報告書を挙げていただきたい。`CITATION.cff` にも同じ情報を記しており、GitHub では「Cite this repository」に表示される。

## 連絡先

コード、設定又は報告書の誤りは、ambage.lab@gmail.com で受け付ける。
