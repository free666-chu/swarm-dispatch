<p align="center">
  <img src="https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/branding/logo.png" width="150" alt="swarm-dispatch">
</p>

<h1 align="center">swarm-dispatch</h1>

<h3 align="center">複雑なタスクをエージェント群に：分担・相互レビュー・1 本の成果物へ</h3>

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
  <a href="README.zh-TW.md"><img src="https://img.shields.io/badge/%E7%B9%81%E9%AB%94%E4%B8%AD%E6%96%87-1f1f1f?style=for-the-badge" alt="繁體中文"></a>
  <a href="README.ja.md"><img src="https://img.shields.io/badge/%E6%97%A5%E6%9C%AC%E8%AA%9E-D4AF37?style=for-the-badge" alt="日本語"></a>
</p>

<p align="center">
  <a href="#これは何か">これは何か</a> ·
  <a href="#主な機能">主な機能</a> ·
  <a href="#仕組み">仕組み</a> ·
  <a href="#クイックスタート">クイックスタート</a> ·
  <a href="#設定項目">設定項目</a> ·
  <a href="#セキュリティ">セキュリティ</a> ·
  <a href="https://github.com/free666-chu/swarm-dispatch/releases">リリース</a>
</p>

---

## これは何か

ひとつのモデルに依頼を渡すと、下書きが 1 版返ってきて終わり、というのがよくある流れです。swarm-dispatch は別の道を取ります。まず依頼を依存関係つきのタスクグラフに分解し、複数のエージェントに分担させ、レビュー工程で互いに穴を探させ、最後に 1 つの成果物へ統合します。

すべてローカルで動作し、`127.0.0.1` のみで待ち受ける Web コンソールが付きます。タスクの状態、イベントの流れ、生成されたファイルが 1 か所で見えます。

## 役割

| 役割 | 担当 |
|:--|:--|
| **Queen** | 依頼をタスクグラフに分解し、各ステップの合格基準を明記する |
| **Builder** | 各タスクを並列実行。Web 検索、コード実行、文書・グラフ生成を呼び出せる |
| **Critic** | 成果物が基準を満たすか、重複していないかを点検。複数案は投票で決める |
| **Recorder** | 合格した結果を 1 つの文書に統合する |

## 向いている用途

- 依存関係のある長い多段タスク：調査レポート、案の比較、資料整理、技術選定
- 「書く—評価する—直す」を何度も回したい文章
- 工程ごとに別モデルを使いたい場合：分解と裁定は強いモデル、大量実行は速いモデル
- データをローカルの外に出したくない場面

向かない用途：1 回の応答で足りる質問、応答遅延に非常に敏感な処理。

## 主な機能

| 機能 | 内容 |
|:--|:--|
| タスクグラフのスケジューリング | 依存が未完了のタスクは実行キューに入らない。同じタスクを二重に取得しない |
| 中断からの再開 | タスクグラフと結果を永続化。プロセスが落ちても前回の進捗から続行できる |
| 要件の追記 | 既存のタスクグラフに新しい要件を追加できる。過去の結果は保持され、新タスクは旧タスクに依存できる |
| モデルのルーティング | 役割単位・エージェント単位でモデルを指定。主モデル失敗時は代替チェーンへ降格 |
| 品質ゲート | 短すぎる／重複／定型文の成果物は再キュー。複数候補は投票と裁定を通す |
| 権限分離 | ファイル読み取り・書き込み・通信の 3 種を個別に許可する |
| ツール呼び出し | Web 検索、コード実行、Excel / PPT / 画像の生成 |
| ローカルコンソール | 単一ファイルのページ + 標準ライブラリの HTTP サーバー。127.0.0.1 のみ待ち受け |
| データとコードの分離 | セッションデータとキーはプログラムディレクトリの外。コードは単独で公開できる |

## 仕組み

```
依頼
  │
  ▼
Queen が分解 ──► タスクグラフ（依存つき、再開可・追記可）
  │
  ├─► Builder A ─┐
  ├─► Builder B ─┼─► Critic の相互レビュー / 投票 ─► Recorder が統合
  └─► Builder C ─┘
```

## ビジュアル

プロジェクトのコンセプトアート（AI 生成、黒×金の SF 調）。「スワーム協調」を 4 つの角度から表現しています。

| | |
|:--:|:--:|
| ![スワームネットワーク](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/01-swarm-network.jpg) | ![司令センター](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/02-command-center.jpg) |
| **スワームネットワーク**：中央ノードから周囲へ広がり、実行ノードがエネルギー線で結ばれる | **司令センター**：タスクグラフ、コードとデータの流れ、進捗カードの 3 画面 |
| ![ハイブ装甲](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/03-hive-armor.jpg) | ![メカクイーン](https://cdn.jsdelivr.net/gh/free666-chu/swarm-dispatch@main/assets/sci-fi/04-mecha-queen.jpg) |
| **ハイブ装甲**：六角形の格子に埋め込まれた回路と光ファイバー。権限とリソースの硬い境界を表す | **メカクイーン**：分解と裁定を担うスケジューラの姿 |

## 実行モード

| モード | やること | 成果物 |
|:--|:--|:--|
| `standard`（既定） | Queen がタスクグラフ化 → Builder が並列執筆 → Critic がレビュー → Recorder が統合 | Markdown の完成稿 1 本 |
| `harness` | アーキテクトがモジュールタスクへ分割 → 各タスクが独立したエージェントエンジンで並列実行 → 統合タスクが仕上げ | ワークスペース内に実在するファイルと検証可能な実行結果 |

Harness モードは v1.2 で作り直しました。アーキテクト（`swarm/planner.py`）が要件を 2〜5 個のモジュールタスクに分割し（ファイルは重複させず、統合タスク以外はインターフェースを固定、統合タスクはちょうど 1 つ）、各タスクは独立したエージェントエンジン（独自のループ・ツール・セッション記録・システムプロンプト）を持ち、ネイティブなツール呼び出し（Read / Write / Edit / Bash / Glob / Grep / WebSearch / WebFetch）で作業します。最後に統合タスクが配線とスモークテストを行います。同じツールを同じ引数で 3 回続けて呼ぶと遮断されます。`agent_sdk/` が必要です（v1.2.1 から本リポジトリに統合、独立リポジトリ・独立バージョンは廃止）。探索順：pip で入れた agent_sdk → `SWARM_AGENT_SDK_PATH` → プログラムディレクトリ内の `agent_sdk/` → その隣の `agent_sdk/`。ループ上限は `SWARM_HARNESS_STEPS`（既定 30）。最終回答は短い報告のみで、成果はファイルとして残します。

## クイックスタート

最新リリース：**[v1.2.0 ソースパッケージ](https://github.com/free666-chu/swarm-dispatch/releases/latest)**（約 1.7 MB）。解凍後：
v1.2 以降、このリポジトリには完全なソース（`swarm/`、`ui/`、`run_swarm.py`、デプロイスクリプト）も含まれます。`swarms` フレームワーク本体は同梱していないため、下記の手順で `swarms/` に clone してください。
**Windows ならコマンド不要**：解凍後に `deploy.bat` をダブルクリックしてください。Python の検出と導入、仮想環境の作成、依存関係のインストール、設定ファイルの生成を行い、最後にコンソールを起動するか確認します。

以下は手動インストール（macOS / Linux、または各手順を自分で管理したい場合）：

```bash
cd swarm-dispatch

python -m venv swarms/.venv
swarms/.venv/Scripts/activate          # Windows；macOS/Linux は source swarms/.venv/bin/activate
pip install -r swarms/requirements.txt
pip install -e swarms/

# キーとデータはプログラムディレクトリの外に置く
mkdir ../swarm_data && cp .env.example ../swarm_data/.env
# ../swarm_data/.env を編集し DEEPSEEK_API_KEY を設定

python run_swarm.py --goal "ここに依頼を書く"
```

Windows なら `start_swarm.bat` をダブルクリックし、メニューからローカルコンソールを起動できます（既定 http://127.0.0.1:8848）。

## 設定項目

| 変数 | 役割 | 既定値 |
|:--|:--|:--|
| `DEEPSEEK_API_KEY` | モデルサービスのキー | 必須 |
| `SWARM_MODEL_MAP` | 役割 / エージェント → モデルの対応（JSON） | 空。すべて既定モデル |
| `SWARM_MODEL_FALLBACK` | 代替モデルのチェーン（カンマ区切り） | 空 |
| `SWARM_ENV_FILE` | 設定ファイルのパスを明示 | 自動探索 |
| `SWARM_DATA_DIR` | データディレクトリ | プログラムディレクトリ隣の `swarm_data` |
| `SWARM_TOOL_STEPS` | 1 タスクあたりのツール呼び出し上限 | 8 |
| `SWARM_HARNESS_STEPS` | Harness モードのループ上限ステップ数 | 30 |

## ディレクトリ構成

```
swarm/            オーケストレーション中核（タスクプール、権限、投票、品質検査、セッション、ツール）
ui/               ローカル Web コンソール（server.py / index.html / watch_ui.py）
swarms/           swarms ライブラリのソース
assets/sci-fi/    コンセプトビジュアル
assets/branding/  プロジェクトマーク
run_swarm.py      CLI エントリ（--goal / --resume / --append）
start_swarm.bat   起動スクリプト（Windows）
```

## セキュリティ

- リポジトリにもリリースパッケージにも、キー・セッションデータ・実行成果物は含まれません
- キーとデータディレクトリは既定でプログラムディレクトリの外にあり、コードはそのまま公開できます
- コンソールは `127.0.0.1` のみ待ち受け、ポートを外部に公開しません
- セッションを削除すると、そのセッションのタスク状態、イベントログ、一時下書き、納品物もまとめて削除されます
- `check_before_push.ps1` で、コミット前にキーやデータの残留を検査できます

## ステータス

v1.2.0、初期段階。Windows を優先、Python 3.11 以上。変更点は [CHANGELOG.md](CHANGELOG.md) を参照。issue での報告・提案を歓迎します（[issues](https://github.com/free666-chu/swarm-dispatch/issues)）。

<p align="center"><sub>English · 简体中文 · 繁體中文 · 日本語 &nbsp;|&nbsp; <a href="README.en.md">English</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a></sub></p>
