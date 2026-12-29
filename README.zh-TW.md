<p align="center">
  <img src="https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/branding/logo.png" width="150" alt="swarm-dispatch">
</p>

<h1 align="center">swarm-dispatch</h1>

<h3 align="center">把複雜任務拆給一群 Agent：分工、互評、彙整成稿</h3>

<p align="center">
  <a href="https://github.com/free666-chu/swarm-dispatch/releases/latest"><img src="https://img.shields.io/badge/release-v1.2.0-D4AF37?style=for-the-badge" alt="release"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?style=for-the-badge&amp;logo=python&amp;logoColor=white" alt="python">
  <img src="https://img.shields.io/badge/platform-Windows-0078D4?style=for-the-badge" alt="platform">
  <img src="https://img.shields.io/badge/agents-4%20roles-D4AF37?style=for-the-badge" alt="agents">
  <img src="https://img.shields.io/badge/console-127.0.0.1%3A8848-1f1f1f?style=for-the-badge" alt="console">
</p>

<p align="center">
  <a href="README.en.md"><img src="https://img.shields.io/badge/English-1f1f1f?style=for-the-badge" alt="English"></a>
  <a href="README.zh-CN.md"><img src="https://img.shields.io/badge/%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-1f1f1f?style=for-the-badge" alt="简体中文"></a>
  <a href="README.zh-TW.md"><img src="https://img.shields.io/badge/%E7%B9%81%E9%AB%94%E4%B8%AD%E6%96%87-D4AF37?style=for-the-badge" alt="繁體中文"></a>
  <a href="README.ja.md"><img src="https://img.shields.io/badge/%E6%97%A5%E6%9C%AC%E8%AA%9E-1f1f1f?style=for-the-badge" alt="日本語"></a>
</p>

<p align="center">
  <a href="#這是什麼">這是什麼</a> ·
  <a href="#核心能力">核心能力</a> ·
  <a href="#運作原理">運作原理</a> ·
  <a href="#快速開始">快速開始</a> ·
  <a href="#設定項">設定項</a> ·
  <a href="#安全設計">安全設計</a> ·
  <a href="https://github.com/free666-chu/swarm-dispatch/releases">發行版</a>
</p>

---

## 這是什麼

常見做法是把需求丟給一個模型，等它一次給出答案。swarm-dispatch 換了條路：先把需求拆成一張帶相依關係的任務圖，交給多個 Agent 分工完成，再由審查環節互相挑錯，最後彙整成一份成稿。

全部在本機執行，附一個只監聽 `127.0.0.1` 的網頁控制台：任務狀態、事件流、產出檔案都在一處可見。

## 角色分工

| 角色 | 職責 |
|:--|:--|
| **Queen** | 把需求拆成任務圖，寫清楚每一步的交付標準 |
| **Builder** | 平行執行各自任務，可呼叫聯網檢索、程式碼執行、文件與圖表產生 |
| **Critic** | 檢查產出是否達標、是否重複，多個候選走投票 |
| **Recorder** | 把通過審查的結果合併成一份可直接使用的文件 |

## 適用場景

- 多步驟、彼此相依的長任務：調研報告、方案比較、資料整理、技術選型
- 需要「寫—評—改」多輪琢磨的文稿
- 希望不同環節使用不同模型：強模型負責拆解與裁決，快模型負責批次執行
- 要求資料只留在本機的場景

不適合：一句話即可回答的問題，以及對延遲極敏感的任務。

## 核心能力

| 能力 | 說明 |
|:--|:--|
| 任務圖排程 | 相依條件未滿足的任務不進入執行佇列，同一任務不會被重複領取 |
| 中斷續跑 | 任務圖與結果會持久化，行程中斷後可從上次進度繼續 |
| 任務追加 | 可在既有任務圖後追加新需求，舊結果保留，新任務可相依舊任務 |
| 多模型路由 | 依角色或依 Agent 指定不同模型，主模型失敗時依備用鏈降級 |
| 品質閘門 | 過短、重複或空話的產出會被退回重排；多個候選走投票與裁判挑選 |
| 權限隔離 | 讀檔、寫檔、聯網三類能力分別授權 |
| 工具呼叫 | 聯網檢索、程式碼執行、Excel / PPT / 圖片產生 |
| 本機控制台 | 單一檔案頁面 + 標準庫 HTTP 服務，僅監聽 127.0.0.1 |
| 資料與程式分離 | 工作階段資料與金鑰存放在程式目錄之外，程式碼可獨立發布 |

## 架構演進：兩套架構，一條時間線

專案在 v1.2 換過一次內核，所以你會看到兩種完全不同的描述。看版本號就知道在說哪一套。

| 版本 | 日期 | 主架構 | 預設模式 | 倉庫裡有原始碼 |
|:--|:--|:--|:--|:--|
| v1.0.0 | 2026-12-24 | 四角色：Queen → Builder → Critic 投票 → Recorder | `standard` | 否，隨發行包分發 |
| v1.0.1 | 2026-12-24 | 同上（修發佈包缺原始碼、補部署依賴檢測） | `standard` | 否 |
| v1.1.0 | 2026-12-25 | 四角色為預設，另加 Harness 自製工具迴圈（雛形） | `standard` | 否 |
| v1.2.0 | 2026-12-27 | **Harness 重做**：架構師拆模組 → 獨立引擎並行 → 整合任務收尾；四角色保留為 `standard` | `standard`（可切 `harness`） | 是，`swarm/` 與 `ui/` 入庫 |
| v1.2.1 | 2026-12-27 | 同上，`agent_sdk` 併入倉庫、橋接四級查找 | 同上 | 是，含 `agent_sdk/` |

### v1.0 – v1.1：四角色協作

需求 → **Queen** 拆成帶依賴的任務圖 → **Builder** 並行認領、各自撰寫 → **Critic** 交叉評審打分、多候選走投票 → **Recorder** 合併成稿。

四個角色主要靠「交稿 + 被評」聯繫，差別在提示詞與職責；產出是一份 Markdown 成稿，不執行程式、不產出可執行檔案。適合技術方案、需求文件、調研報告、白皮書這類能拆成 4–8 章、要成體系的長文件。

v1.0.x 與 v1.1.0 的程式碼當時透過發行包分發，倉庫裡只放了文件與視覺素材，這也解釋了為什麼早期 README 通篇在講 Queen / Builder / Critic / Recorder。

### v1.2 起：架構師 + 獨立引擎並行

需求 → **架構師**（`swarm/planner.py`）拆成 2–5 個檔案不重疊的模組任務，非整合任務寫死介面簽名，指定恰好一個整合任務 → 每個任務拿到自己的 **AgentEngine**（獨立迴圈、工具集、工作階段紀錄、系統提示詞），並行讀、寫、跑、修 → **整合任務**接線並做冒煙測試，產出工作區裡真實存在的檔案。

成員之間不再互相打分：它們是各自獨立幹活的執行單元，判定完成的標準是「工作區裡有真實檔案 + 能跑出結果」，最終回答只做簡短彙報。

### 兩套架構對照

| 維度 | v1.0 – v1.1 四角色 | v1.2 起 Harness |
|:--|:--|:--|
| 拆解者 | Queen，一次性出任務圖 | 架構師，拆 2–5 個模組任務並寫死介面 |
| 執行單元 | Builder，共用一套提示詞風格 | 每個任務一個獨立 AgentEngine，迴圈／工具／工作階段各一份 |
| 協作方式 | 交稿 → 交叉評審 → 多候選投票 → 彙總 | 各幹各的，檔案不重疊，最後整合任務接線 |
| 產出 | 一份 Markdown 成稿 | 工作區裡的真實檔案與可執行結果 |
| 完成判定 | 評審分數 + 反偷懶質檢 | 有真實檔案、能跑出結果 |
| 典型任務 | 方案、報告、白皮書 | 小型工程任務、腳本、可執行原型 |
| 主要程式碼 | `swarm/queen.py`、`workers.py`、`judge.py` | `swarm/planner.py`、`agent_sdk_bridge.py`、`agent_sdk/` |

### 為什麼要換

- 舊架構把「判斷對錯」當成協作方式：成員多次互評與投票，但每個成員本身沒有獨立的執行閉環，寫出來的東西不能跑。
- 評審與投票串行發生在寫作之後，任務越長，等待與 token 開銷越大。
- 新架構裡每個成員是獨立 Harness：自己讀、自己寫、自己跑、自己修，只對「產物能不能用」負責。

### 現在跑的是哪套

- 預設 `SWARM_MODE=standard`，即四角色流程；長文件類任務用它最省事。
- 切到 `harness` 才走新架構；工程類任務用這個。
- v1.2.1 兩套並存，共用同一份設定、工作階段目錄與本機控制台。

一句話分辨：看到「任務圖、Critics 投票、Recorder 彙總」是 v1.0–v1.1 的描述；看到「架構師拆模組、每個任務一個引擎、整合任務收尾」是 v1.2 起的描述。

---

## 運作原理

```
需求
  │
  ▼
Queen 拆解 ──► 任務圖（帶相依，可續跑、可追加）
  │
  ├─► Builder A ─┐
  ├─► Builder B ─┼─► Critic 交叉審查 / 投票 ─► Recorder 彙整成稿
  └─► Builder C ─┘
```

## 視覺

專案概念視覺，AI 產生，黑金科幻風格，從四個角度表達「蜂群協作」。

| | |
|:--:|:--:|
| ![蜂群網路](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/01-swarm-network.jpg) | ![指揮中心](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/02-command-center.jpg) |
| **蜂群網路**：中央節點向四周擴散，執行節點由能量線連成拓撲 | **指揮中心**：任務圖、程式碼與資料流、進度卡片三塊螢幕 |
| ![蜂巢裝甲](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/03-hive-armor.jpg) | ![機械蜂后](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/04-mecha-queen.jpg) |
| **蜂巢裝甲**：六邊形格柵中的電路與光纖，表達權限與資源的硬邊界 | **機械蜂后**：負責拆解與裁決的排程者形象 |

## 執行模式

| 模式 | 做什麼 | 產出 |
|:--|:--|:--|
| `standard`（預設） | Queen 拆圖 → Builder 並行寫 → Critic 評審 → Recorder 彙總 | 一份 Markdown 成稿 |
| `harness` | 架構師拆模組 → 每個模組一個獨立 Agent 引擎並行執行 → 整合任務拼成品 | 工作目錄裡真實存在的檔案與可驗證的執行結果 |

Harness 模式於 v1.2 重做：架構師（`swarm/planner.py`）先把需求拆成 2-5 個模組任務，任務之間檔案不重疊、非整合任務寫死介面簽名，其中恰好一個是整合任務；每個任務各自擁有一個獨立 Agent 引擎（自己的迴圈、工具、工作階段記錄、系統提示詞），透過原生工具呼叫（Read / Write / Edit / Bash / Glob / Grep / WebSearch / WebFetch）完成工作，最後由整合任務接線並補冒煙測試。同一工具、同一參數連續呼叫到第 3 次會被攔下。需要 `agent_sdk/`，自 v1.2.1 起已併入本倉庫（不再單獨發版）。查找順序：已 `pip install` 的 agent_sdk → `SWARM_AGENT_SDK_PATH` → 程式目錄下的 `agent_sdk/` → 程式目錄同層的 `agent_sdk/`。迴圈步數上限由 `SWARM_HARNESS_STEPS` 控制（預設 30）。最終回答只是簡潔彙報，成果必須落到檔案裡。

## 快速開始

最新發行版：**[v1.2.0 原始碼包](https://github.com/free666-chu/swarm-dispatch/releases/latest)**（約 1.7 MB），解壓後：
本倉庫自 v1.2 起同時包含完整原始碼：`swarm/`、`ui/`、`run_swarm.py` 與部署腳本。`swarms` 框架本身不入庫，需依下方說明自行 clone 到 `swarms/`。
**Windows 使用者不用打指令**：解壓後雙擊 `deploy.bat`，它會自動偵測並安裝 Python、建立虛擬環境、安裝相依套件、產生設定檔，最後詢問是否直接啟動控制台。

以下為手動安裝（macOS / Linux，或想自己掌控每一步）：

```bash
cd swarm-dispatch

python -m venv swarms/.venv
swarms/.venv/Scripts/activate          # Windows；macOS/Linux 用 source swarms/.venv/bin/activate
pip install -r swarms/requirements.txt
pip install -e swarms/

# 金鑰與資料放在程式目錄之外
mkdir ../swarm_data && cp .env.example ../swarm_data/.env
# 編輯 ../swarm_data/.env，填入 DEEPSEEK_API_KEY

python run_swarm.py --goal "在這裡寫需求"
```

Windows 也可直接雙擊 `start_swarm.bat`，從選單啟動本機控制台（預設 http://127.0.0.1:8848）。

## 設定項

| 變數 | 作用 | 預設 |
|:--|:--|:--|
| `DEEPSEEK_API_KEY` | 模型服務金鑰 | 必填 |
| `SWARM_MODEL_MAP` | 角色 / Agent 到模型的對應（JSON） | 空，全部用預設模型 |
| `SWARM_MODEL_FALLBACK` | 備用模型鏈，逗號分隔 | 空 |
| `SWARM_ENV_FILE` | 指定設定檔路徑 | 自動尋找 |
| `SWARM_DATA_DIR` | 資料目錄 | 程式目錄同層的 `swarm_data` |
| `SWARM_TOOL_STEPS` | 單一任務的工具呼叫步數上限 | 8 |
| `SWARM_HARNESS_STEPS` | Harness 模式的迴圈步數上限 | 30 |

## 目錄結構

```
swarm/            協作核心（任務池、權限、投票、品質檢查、工作階段、工具）
ui/               本機 Web 控制台（server.py / index.html / watch_ui.py）
swarms/           swarms 函式庫原始碼
assets/sci-fi/    概念視覺圖
assets/branding/  專案標識
run_swarm.py      命令列入口（--goal / --resume / --append）
start_swarm.bat   啟動腳本（Windows）
```

## 安全設計

- 儲存庫與發行包中不含任何金鑰、工作階段資料或執行產物
- 金鑰與資料目錄預設位於程式目錄之外，程式碼可獨立公開
- 控制台僅監聽 `127.0.0.1`，不對外暴露連接埠
- 刪除工作階段時，該工作階段的任務狀態、事件日誌、暫存草稿與交付檔案一併移除
- 提供 `check_before_push.ps1`，提交前掃描金鑰與資料殘留

## 狀態

v1.2.0，早期版本，優先支援 Windows，Python 3.11+。版本變更見 [CHANGELOG.md](CHANGELOG.md)。問題與建議請開 [issue](https://github.com/free666-chu/swarm-dispatch/issues)。

<p align="center"><sub>English · 简体中文 · 繁體中文 · 日本語 &nbsp;|&nbsp; <a href="README.en.md">English</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a></sub></p>
