# 試験用の実データ

- hk_idds_imports_03019210_202301_202302.json
  - 取得元：香港 政府統計処 Trade-IDDS API（2026-11-29 取得）
  - 条件：輸入（ttype=1）、原産国 CA・US・HT・MR、HKHS 03019210、2023年1月〜2月、数量（QCm）と金額（VCm）
  - 応答のうち、試験に必要な項目だけを残したもの（header.status と dataSet の一部の項目）
  - 出典：Census and Statistics Department, Hong Kong SAR Government（DATA.GOV.HK の利用条件に従う）
  - ハイチ（HT）は当該期間の記録がないため、応答に含まれない（API の注記：「Countries of origin with nil records is omitted.」）

- jp_estat_import_2025_030192.csv
  - 取得元：財務省「貿易統計」品別国別表（輸入、2025年1〜12月：確定）、e-Stat の CSV（statInfId=000040524640、2026-11-30 取得）
  - 元のファイル（ik-100h2025i001.csv、452,030 バイト、SHA-256 bfa922720f1e4794b5628d9404b4d7d1bc47f1b8cccdada0e80d842472e6536a）から、見出しの行と 0301.92 の行だけを抜き出したもの
  - 出典：財務省「貿易統計」（政府標準利用規約 第2.0版）
