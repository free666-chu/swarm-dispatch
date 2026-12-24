# swarm-dispatch

**言語を選択 · Choose your language：**
[English](README.en.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md)

> **swarms + DeepSeek** で作られたスワーム型マルチエージェント協調システム：ひとつの依頼 → タスク DAG → 並列ワーカー → 相互レビューと投票 → 完成物の集約。ローカル Web コンソール付き。

## ダウンロード

最新リリース：**[v1.0.0 ソースパッケージ](https://github.com/free666-chu/swarm-dispatch/releases/latest)** — 約 2 MB、428 ファイル。解凍して下の「クイックスタート」へ。仮想環境・ローカルモデル・API キー・セッションデータは**含まれません**。

## ビジュアル

本プロジェクトの**コンセプトアート**（AI 生成、黒×金の SF 調）。「スワーム協調」をネットワークトポロジ、司令センター、ハイブ装甲、クイーン本体の 4 つのイメージに分解しています。

| | |
|---|---|
| ![スワームネットワーク](assets/sci-fi/01-swarm-network.jpg) | ![司令センター](assets/sci-fi/02-command-center.jpg) |
| **スワームネットワーク**：中央の Queen ノードから数十の実行ノードへ金色のエネルギー線が伸びるトポロジ——タスク DAG のスケジューリング構造に対応 | **司令センター**：ホログラム 3 面がタスクグラフ、コード／データストリーム、進捗カード——ローカルコンソールの 3 カラム構成に対応 |
| ![ハイブ装甲](assets/sci-fi/03-hive-armor.jpg) | ![メカクイーン](assets/sci-fi/04-mecha-queen.jpg) |
| **ハイブ装甲**：六角形のセルに回路と光ファイバーが埋め込まれる——権限分離とリソース統治の「硬い境界」に対応 | **メカクイーン**：金色合金の躯体、腹部のエネルギーコア、電弧を伴う羽ばたき——分解と裁定を担う Queen に対応 |

## どう動くか

```
ひとつの依頼
   │
   ▼
 Queen が分解 ──► タスク DAG（依存関係つき、中断再開可・追記可）
   │
   ├─► Builder A ─┐
   ├─► Builder B ─┼─► Critic の相互レビュー / 多数決 ─► Recorder が集約
   └─► Builder C ─┘
```

- **Queen**：依頼を依存関係つきのタスクグラフに分解し、各ステップの要件を明文化
- **Builder**：並列実行。Web 検索、コード実行、Excel／PPT／画像の生成まで実際に行う
- **Critic**：穴を探し、合意度を測り、複数案は投票で決める
- **Recorder**：結論をそのまま納品できる文書にまとめる

## 主な機能

| 機能 | 内容 |
|---|---|
| タスク DAG スケジューリング | 依存が未完了のタスクは出庫しない／同じタスクを 2 つのワーカーが取り合わない |
| 三道ゲート | 権限分離（読み／書き／通信を分割）、手抜き防止（短すぎ・重複・定型文は再キュー）、投票 |
| 長期タスク | `--append` で既存のタスクグラフに新規要件を追記。旧結果は保持され、新タスクは旧タスクに依存できる |
| モデル混在 | 役割単位・エージェント単位で別モデルを指定。主モデル失敗時は代替モデルへ自動降格 |
| 中断再開 | プロセスが落ちても `--resume` で前回の進捗から継続 |
| データ分離 | セッションデータとキーはプログラムディレクトリの外。コードはそのまま公開できる |
| ローカルコンソール | 単一ファイルのページ + 標準ライブラリの HTTP サーバー。127.0.0.1 のみ待ち受け |

## クイックスタート

```bash
git clone https://github.com/free666-chu/swarm-dispatch.git
cd swarm-dispatch

python -m venv swarms/.venv
swarms/.venv/Scripts/activate          # Windows；macOS/Linux は source swarms/.venv/bin/activate
pip install -r swarms/requirements.txt
pip install -e swarms/

# キーはプログラムディレクトリの外に置き、コミットしない
mkdir ../swarm_data && cp .env.example ../swarm_data/.env
# ../swarm_data/.env を編集して DEEPSEEK_API_KEY を設定

python run_swarm.py --goal "依頼内容を書く"
```

Windows なら `start_swarm.bat` をダブルクリックし、メニューからローカルコンソールを開けます（既定 http://127.0.0.1:8848）。

## ディレクトリ構成

```
swarm/            オーケストレーション中核（タスクプール、権限、投票、手抜き防止、セッション、ツール）
ui/               ローカル Web コンソール（server.py / index.html / watch_ui.py）
swarms/           swarms ライブラリのソース
assets/sci-fi/    コンセプトビジュアル
run_swarm.py      CLI エントリ（--goal / --resume / --append）
start_swarm.bat   ワンクリック起動（Windows）
```

## セキュリティ

- リポジトリに API キー・セッションデータ・実行成果物は**一切含まれません**。`.env` とデータディレクトリはプログラムディレクトリの外にあります
- キーは `<プログラムの親ディレクトリ>/swarm_data/.env` のみに書き込むため、コードを公開しても漏れません
- セッション削除 = そのセッションのタスク状態、イベントログ、サンドボックスの下書き、納品物を完全に削除

## ステータス

個人プロジェクト、v1.0 開発中。issue での報告・提案を歓迎します。
