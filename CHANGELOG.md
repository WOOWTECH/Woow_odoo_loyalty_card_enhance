# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased] - 2026-12-28

### Added

#### woow_loyalty_consign_pos (18.0.1.1.0)
- 收銀台退貨時，由寄品卡核銷的品項會依退貨數量退回同一張寄品卡的同一個品項；支援部分數量、多個品項與分次退貨，
  合計不會超過原本核銷的數量。原本退貨不會退回寄品，也沒有提示
- 退貨明細與收據會註明「退回寄品卡」；按「付款」時先提示哪些品項會退回哪位顧客的卡
- 寄品卡已封存、卡片不屬於這位顧客，或超過可退回的數量時，付款前就會說明原因；已到期的卡仍會退回並提醒到期日
- 後台的「退回產品」付款後同樣會退回寄品卡。升級前已完成的退貨維持原狀，不會補退

#### woow_loyalty_consign (18.0.8.0.5)
- 核銷退回的寄品動帳可記錄造成退回的單據（例如退貨訂單）

### Fixed

#### woow_loyalty_consign_pos (18.0.1.0.6)
- POS 寄品核銷視窗：數量還在輸入、尚未離開欄位時，其他品項的數量變動不再把它改回原本的數字；
  按「確認核銷」會採用畫面上輸入的數量（仍以可用數量為上限）
- 測試不再依賴產品編號順序、幣別小數位數，以及是否安裝其他會列出 POS 設定欄位的模組

#### woow_loyalty_consign_pos (18.0.1.0.5)
- POS 寄品核銷視窗的「＋」「－」改為一次 1 個單位（原本照計量單位的進位精度，預設單位都是一次 0.01）；
  進位精度大於 1 的單位維持以該數量為一級，小數仍可直接輸入
- 輸入超過可用數量或負數後，欄位會顯示實際採用的數量，不再停留在被拒絕的數字
- 可用數量、剩餘數量與輸入的小數不再出現 10.870000000000001 這類尾數
- 可用數量的底色與字級改為看得清楚，數量欄位加寬到放得下小數
- 中文介面的「品項」欄名不再隨機變成「項目」（與內建模組的同一個英文詞衝突）
- 掃描已用完的寄品卡時顯示「這張寄品卡已沒有可核銷的品項。」，不再只有空白表格
- 已用完、只剩浮點尾數（例如 1.1e-16）的品項不再以「可用 0」出現在核銷視窗
- 「可用」會扣掉目前這張未付款訂單已加入的數量，不會再讓收銀員重複選取、到付款才被拒絕；移除明細後數量立即加回。
  全部都已加入時顯示「○○ 的寄品都已加入這張訂單。」
- 進入付款後又回頭改數量、移除明細或更換客戶時，伺服器會放掉這張訂單原本的保留量；原本會一直佔住到
  保留逾時（30 分鐘），這段時間選不回原本的數量
- 保留量逾時後，再按一次「付款」會重新保留；原本要改數量或取消重開才能付款
- 關閉收銀機時若有兩張以上已存到伺服器的未付款訂單，按「取消訂單」不再出錯；每張訂單的寄品保留量都會釋放
- 寄品核銷明細不能再用數字鍵盤改數量或單價（原本改了之後付款會被拒絕），會提示改從「寄品核銷」重新加入；
  按一次 ⌫ 就移除整筆明細
- 掃描的寄品卡若品項都已在這張訂單內，改為提示「這張寄品卡的品項都已加入這張訂單。」，不再顯示卡片已用完

#### woow_loyalty_consign (18.0.8.0.4)
- 剩餘數量不到計量單位進位精度一半的寄品明細（浮點尾數，例如 1.1e-16）視為已用完，不再一直顯示為使用中；
  升級時會修正既有明細的狀態與寄品卡的使用中品項數，數量與金額不變

### Changed

- 文件改用中性的示例名稱與網址

## [Unreleased] - 2026-12-27

所有模組改為英文原文、中文走翻譯檔，並補上模組圖示；同時包含先前已合併、尚未發版的修正。

### Changed

- 模組名稱、欄位、選單、畫面、報表、通知信與錯誤訊息的原文改為英文，既有中文逐字移到 `i18n/zh_TW.po`；
  使用正體中文的網站看到的字不變，使用英文的網站不再出現中文
- 原本只有英文的錯誤訊息與欄位補上正體中文
- 每個模組都附上完整的 `.pot`
- 補上 10 個模組的圖示，會員中心原本的空白底圖也換成同一套樣式
- 新的資料庫中，寄存通知信依序採用客戶語言、公司語言；網站有正體中文時不會因為客戶沒設語言而寄出英文。
  既有資料庫的通知信範本內容與語言設定不動

### Fixed

- 舊資料庫的寄存通知信仍引用已移除的到期日欄位而寄不出去：升級時移除該欄並改用目前可用數量，保留各語言的自訂文字；
  在編輯器改過的內文（含不斷行空白、多個最上層區塊）與最早一版的範本也會修復
- 上述修復與原文改英文的升級步驟都移到 18.0.8.0.3，從 18.0.8.0.0、18.0.8.0.1、18.0.8.0.2 升級都會執行，重複執行不會改變結果
- 會員入口的寄品卡列表在手機上直接看得到剩餘數量與金額；明細頁的「返回編輯」連到正確的後台畫面
- 網站購物車可以用寄品餘額核銷未指定公司的共用商品
- POS 收銀員不需要額外權限就能完成或取消自己訂單的寄品核銷

| 模組 | 版本 |
|---|---|
| woow_loyalty_consign | 18.0.8.0.3 |
| woow_consign_booking | 18.0.2.0.3 |
| woow_member_center | 18.0.2.0.4 |
| woow_loyalty_consign_pos | 18.0.1.0.4 |
| woow_loyalty_consign_website_sale、woow_mc_membership | 18.0.1.0.3 |
| woow_mc_consign | 18.0.1.0.5 |
| woow_mc_coupon、woow_mc_ewallet、woow_mc_gift_card、woow_mc_loyalty | 18.0.1.0.4 |

## [Unreleased] - 2026-10-19

收編兩個客戶站的站上修改。

### Fixed

#### woow_member_center (18.0.2.0.1)
- Portal 首頁的會員中心入口卡片加上 `config_card`，計數為 0 時也顯示（與各子模組卡片一致）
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
