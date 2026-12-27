# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased] - 2026-12-27

所有模組改為英文原文、中文走翻譯檔，並補上模組圖示。沒有改變任何流程或計算。

### Changed

- 模組名稱、欄位、選單、畫面、報表、通知信與錯誤訊息的原文改為英文，既有中文逐字移到 `i18n/zh_TW.po`；
  使用正體中文的網站看到的字不變，使用英文的網站不再出現中文
- 原本只有英文的錯誤訊息與欄位補上正體中文
- 每個模組都附上完整的 `.pot`
- 補上 10 個模組的圖示，會員中心原本的空白底圖也換成同一套樣式
- 新的資料庫中，寄存通知信依序採用客戶語言、公司語言；網站有正體中文時不會因為客戶沒設語言而寄出英文。
  既有資料庫的通知信範本內容與語言設定不動

| 模組 | 版本 |
|---|---|
| woow_loyalty_consign | 18.0.8.0.1 |
| woow_consign_booking | 18.0.2.0.2 |
| woow_member_center | 18.0.2.0.3 |
| woow_loyalty_consign_pos、woow_mc_membership | 18.0.1.0.2 |
| woow_loyalty_consign_website_sale | 18.0.1.0.1 |
| woow_mc_consign、woow_mc_coupon、woow_mc_ewallet、woow_mc_gift_card、woow_mc_loyalty | 18.0.1.0.3 |

## [Unreleased] - 2026-10-19

收編 mujimed／inzense 兩站的站上修改（woow_paas_platform#1861）。

### Fixed

#### woow_member_center (18.0.2.0.1)
- Portal 首頁的會員中心入口卡片加上 `config_card`，計數為 0 時也顯示（與各子模組卡片一致；來自 mujimed）
- 明細歷史頁的麵包屑標籤（E-Wallet／Loyalty Card／Gift Card／Coupon）改為可翻譯，補 zh_TW

#### woow_mc_coupon／woow_mc_ewallet／woow_mc_gift_card／woow_mc_loyalty (18.0.1.0.1)
- zh_TW「Transaction History」統一譯為「交易紀錄」（與 woow_member_center 一致）

#### woow_loyalty_consign (18.0.8.0.0，不變)
- 撤銷 PR #2：consign token model 維持原設計（只在 sudo 下使用、不給一般 ACL），
  `test_internal_serialization_tokens_have_no_generic_acl` 恢復通過

## [18.0.1.0.0] - 2026-05-07

### Added

#### woow_member_center
- Unified member center portal hub page
- Support for eWallet, loyalty points, gift cards, coupons, and membership
- Mobile-first responsive design with SVG icons
- Deep links to individual card detail pages
