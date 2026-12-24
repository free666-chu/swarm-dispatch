# swarm-dispatch

**選擇語言 · Choose your language：**
[English](README.en.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md)

> 以 **swarms + DeepSeek** 打造的蜂群式多智能體協作系統：一句需求 → 任務 DAG → 平行 Worker → 交叉投票 → 彙整成稿，內建本機 Web 控制台。

## 下載

最新發行版：**[v1.0.0 原始碼包](https://github.com/free666-chu/swarm-dispatch/releases/latest)** —— 約 2 MB、428 個檔案，解壓後照下面的「快速開始」安裝即可。壓縮包**不含**虛擬環境、本機模型、任何金鑰與工作階段資料。

## 視覺預覽

下列圖片是為本專案製作的**概念視覺**（AI 生成，黑金科幻風格）：把「蜂群協作」拆成網路拓撲、指揮中心、蜂巢硬體、蜂后本體四種意象。

| | |
|---|---|
| ![蜂群網路](assets/sci-fi/01-swarm-network.jpg) | ![指揮中心](assets/sci-fi/02-command-center.jpg) |
| **蜂群網路**：中央 Queen 節點向四周擴散，數十個執行節點由金色能量線連成拓撲——對應任務 DAG 的排程結構 | **指揮中心**：三面全像投影分別是任務圖、程式碼與資料流、進度卡片——對應本機 Web 控制台的三欄版面 |
| ![蜂巢裝甲](assets/sci-fi/03-hive-armor.jpg) | ![機械蜂后](assets/sci-fi/04-mecha-queen.jpg) |
| **蜂巢裝甲**：六邊形格柵裡嵌著電路與光纖——對應權限隔離與資源治理的「硬邊界」 | **機械蜂后**：金色合金軀體、腹部能量核心、電弧振翅——對應負責拆解與裁決的 Queen |

## 運作方式

```
一句需求
   │
   ▼
 Queen 拆解 ──► 任務 DAG（帶相依關係，可中斷續跑、可持續追加）
   │
   ├─► Builder A ─┐
   ├─► Builder B ─┼─► Critic 交叉審查 / 多票表決 ─► Recorder 彙整成稿
   └─► Builder C ─┘
```

- **Queen**：把需求拆成帶相依關係的任務圖，寫清楚每一步的具體要求
- **Builder**：平行執行，可真正呼叫聯網檢索、執行程式碼、產生 Excel/PPT/圖片
- **Critic**：找漏洞、算共識度，多個方案走投票
- **Recorder**：把結論彙整成可直接交付的文件

## 核心特性

| 特性 | 說明 |
|---|---|
| 任務 DAG 排程 | 相依條件未滿足不會出列，同一任務不會被兩個 Worker 搶走 |
| 三道閘門 | 權限隔離（讀/寫/聯網分權）、防偷懶（太短/重複/空話退回重排）、投票表決 |
| 長期任務 | `--append` 在既有任務圖後追加新需求，舊結果保留、新任務可相依舊任務 |
| 多模型混用 | 可依角色/Agent 指定不同模型，主模型出錯時自動降級到備用模型 |
| 中斷續跑 | 行程被砍後用 `--resume` 從上次進度繼續 |
| 資料分離 | 工作階段資料與金鑰存放在程式目錄之外，程式碼可直接公開 |
| 本機控制台 | 單一檔案頁面 + 標準庫 HTTP 服務，只監聽 127.0.0.1 |

## 快速開始

```bash
git clone https://github.com/free666-chu/swarm-dispatch.git
cd swarm-dispatch

python -m venv swarms/.venv
swarms/.venv/Scripts/activate          # Windows；macOS/Linux 請用 source swarms/.venv/bin/activate
pip install -r swarms/requirements.txt
pip install -e swarms/

# 金鑰放在程式目錄之外，不會隨程式碼提交
mkdir ../swarm_data && cp .env.example ../swarm_data/.env
# 編輯 ../swarm_data/.env，填入 DEEPSEEK_API_KEY

python run_swarm.py --goal "寫出你的需求"
```

Windows 使用者可直接雙擊 `start_swarm.bat`，依選單開啟本機控制台（預設 http://127.0.0.1:8848）。

## 目錄結構

```
swarm/            協作核心（任務池、權限、投票、防偷懶、工作階段、工具）
ui/               本機 Web 控制台（server.py / index.html / watch_ui.py）
swarms/           swarms 函式庫原始碼
assets/sci-fi/    概念視覺圖
run_swarm.py      命令列入口（--goal / --resume / --append）
start_swarm.bat   一鍵啟動（Windows）
```

## 安全

- 儲存庫內**不含**任何 API 金鑰、工作階段資料或執行產物；`.env` 與資料目錄都在程式目錄之外
- 金鑰只寫在 `<程式目錄同層>/swarm_data/.env`，公開程式碼不會造成外洩
- 刪除工作階段 = 徹底刪除該工作階段的任務狀態、事件日誌、沙箱草稿與交付檔案

## 狀態

個人專案，v1.0 開發中。問題與建議歡迎開 issue。
