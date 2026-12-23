# 情報分析ツール システマ

[![CI](https://github.com/wataruteduka1973/Systema/actions/workflows/ci.yml/badge.svg)](https://github.com/wataruteduka1973/Systema/actions/workflows/ci.yml) [![Documentation](https://github.com/wataruteduka1973/Systema/actions/workflows/docs.yml/badge.svg)](https://github.com/wataruteduka1973/Systema/actions/workflows/docs.yml)

このツールは、ヤフオクの**購入**や**出品**に関する商品の価格や傾向を分析し、ユーザーに最適な意思決定をサポートします。相場データや現在出品中の商品を活用し、市場動向を可視化します。

## ✨ 特徴
- **統一相場検索**: 落札・現在出品・保存済みデータを1画面で検索。
- **ターゲット分析**: 現在出品と落札相場を比較し、購入判断・ウォッチリストを管理。
- **在庫・出品管理**: 購入候補を在庫化し、利益シミュレーションを実施。
- **販売実績分析**: 確定した販売結果を期間・月別・費用内訳で集計。
- **自動更新・アラート・通知**: 保存した条件とウォッチ商品・出品を定期的に取得し、価格下落や終了間近などをアプリ内通知で知らせる。

## 📋 主な機能

| 機能名 | 概要 | 用途 |
|--------|------|------|
| **統一相場検索** (`/taskle/market-search`) | 落札・現在出品・保存済みデータを1つの検索条件で取得 | 購入・出品戦略の策定 |
| **ターゲット分析** (`/taskle/Deep_Analysis_now`) | 現在出品と落札中央値を比較し、購入判断とウォッチリストを管理 | お買い得商品の特定 |
| **相場分析** (`/taskle/Deep_Analysis`) | 約180日分の落札からいまの相場・価格推移・30日後の見込みを表示し、過去時点での当たり具合も検証。保存済みデータの概要も確認 | 相場の理解・落札価格の見通し |
| **出品・在庫管理** (`/taskle/seller-management`) | 購入候補を在庫化し、取得費用・想定利益を計算。自分の出品の追跡と販売結果の確定 | 出品前の採算確認・出品の管理 |
| **販売実績分析** (`/taskle/seller-outcomes`) | 確定した販売結果の売上・費用・利益を集計 | 利益の振り返り |
| **アラートルール** (`/taskle/alerts`) | 価格下落・終了間近・入札停滞などの条件をオーナー単位で設定 | 見逃し防止 |
| **通知センター** (`/taskle/notifications`) | アラート・保存検索の結果を1画面で確認 | 対応漏れの防止 |
| **管理者モニタリング** (`/taskle/developer/`) | staffユーザー向けの読み取り専用ダッシュボード | 稼働状況の把握 |

国内の別市場との価格比較（PayPayフリマが候補）と掘り出し物発見スキャンは設計段階で未実装です。商品画像はトップページのおすすめ、ターゲット分析、ウォッチリスト、アラートの通知で表示し、相場検索と出品・在庫管理では未対応です。詳細は [docs/PROJECT.md](docs/PROJECT.md) と `docs/features/` を参照してください。

## 🛠 技術スタックと設計方針

- **技術**: Python 3.13、Django、PostgreSQL（一時的な確認用にSQLiteも利用可）、Bootstrap、JavaScript
- **品質管理**: pytest（単体・結合・Playwrightによるブラウザー E2E）、Ruff、Black、mypy。`main`へのpushとPull RequestごとにGitHub Actionsで検証し、SphinxドキュメントをGitHub Pagesへ公開
- **設計**: 保存検索・取得結果・ウォッチリストはユーザー単位で分離。スクレイピング・解析・正規化・保存・分析の責務を分け、HTML解析のテストは保存済みのフィクスチャで行い、実サイトへの大量アクセスは行わない
- **方針**: 購入・出品の意思決定を支援するツールです。自動入札・自動出品は対象外で、Yahoo!のIDやパスワードは保存しません

## 🚀 インストール

### すぐに使う（Windows）

1. リポジトリをクローン:
   ```bash
   git clone https://github.com/wataruteduka1973/Systema.git
   cd Systema
   ```

2. `run_systema.bat` を実行（PostgreSQL接続情報が未設定の場合は入力を求められます）

3. `http://127.0.0.1:8000/taskle/` を開く

### Linuxで使う

- 開発: `./run_systema.sh`（`run_systema.bat` と同じ流れ。DB設定は `~/.config/systema/database.env` に所有者だけが読める形で保存できます）
- サーバー運用: Docker Composeで、アプリ（gunicorn）・PostgreSQL・Redis・定期実行をまとめて起動します。

  ```bash
  scripts/linux/create-env.sh --domain example.com   # または、このマシンだけで試すなら --local
  docker compose up -d --build
  scripts/linux/smoke-test.sh example.com
  ```

詳細は [Linuxでの運用](docs/deployment-linux.md) を参照してください。

### 開発環境

標準データベースはPostgreSQLです（一時的な確認のみ`DB_ENGINE=sqlite`でSQLiteを使用可能）。

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

`run_systema.bat` は初回に入力したPostgreSQLのユーザー名・パスワードを、接続確認後に暗号化して保存できます（Windows DPAPI、`.local/` はGit対象外）。保存後は起動時の入力が不要です。Windowsで仮想環境の有効化なしにコマンドを実行したい場合は、`.\scripts\Set-SystemaDatabase.ps1` でPostgreSQL資格情報を一度だけ保存し、以後`.\scripts\Invoke-Systema.ps1 <command>`を使用してください。詳細は [docs/development.md](docs/development.md) と [docs/testing.md](docs/testing.md) を参照してください。

## 📚 ドキュメント

本番公開時は、事前に [本番環境のセキュリティ設定](docs/deployment-security.md) を確認してください。
PostgreSQLの初期スキーマを手動構築する場合は、[PostgreSQLスキーマ構築手順](docs/postgresql-bootstrap.md) を参照してください。

ローカルでは次のコマンドで生成できます。

```powershell
.\document\make.bat clean html
```

`main` ブランチへpushすると、GitHub ActionsがSphinxドキュメントをビルドしてGitHub Pagesへ公開します。初回のみリポジトリの **Settings → Pages → Source** を **GitHub Actions** に設定してください。

## ✅ 品質チェック

通常の開発では、変更差分から必要なテストだけを選ぶ`verify`管理コマンドを使います（Ruff・Black・関連pytest・`manage.py check`・必要に応じてマイグレーション整合性チェックをまとめて実行）。

```powershell
python -m pip install -r requirements-dev.txt
python manage.py verify
python manage.py verify --feature market-search
python manage.py verify --full   # Phase完了時・CI相当のフルスイート
```

CIと同等のカバレッジ計測、および個別ツールの直接実行:

```powershell
mypy
coverage run -m pytest -m "not e2e"
coverage report
```

ローカル本番前提条件（DEBUG無効化・許可ホスト・レート制限・マイグレーション等）を、データを変更せず確認する場合:

```powershell
python manage.py check_release
```

pytest・Ruff・Black・mypy・Sphinx・Linuxコンテナの起動は、`main`へのpushとPull RequestごとにGitHub Actionsでも検証されます。詳細は [docs/testing.md](docs/testing.md) を参照してください。

### ブラウザーE2Eテスト

Playwrightを使った主要画面のE2Eテストは、本番DBに接続せず、SQLiteのテストDBで実行します。Windowsでは次の手順でChromiumを準備します。

```powershell
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
$env:DB_ENGINE = "sqlite"
pytest tests/e2e/test_notifications_browser.py -v
```

すべてのE2Eテストを実行する場合:

```powershell
$env:DB_ENGINE = "sqlite"
pytest -m e2e -v
```

E2Eテスト対象:
- ログイン・初期表示・所有者分離
- トップページ、相場検索、相場分析、ターゲット分析とウォッチリスト
- 出品・在庫管理からの販売結果確定、販売実績分析
- 通知の絞り込みと既読操作、アラート条件、保存検索の取得状況
- 管理者モニタリング
- 390px幅でのレスポンシブレイアウト（横スクロールなし）
- JavaScriptコンソールエラー検出

アラートを保存済みデータだけで手動評価する場合:

```powershell
python manage.py run_alerts --evaluate-only
```

テスト実行環境:
- SQLiteテストDB（本番DB接続なし）
- Chromiumブラウザー
- 仮想テストサーバー (localhost)
- 外部ホスト: 画面が読み込むのはGoogle Fonts（fonts.googleapis.com, fonts.gstatic.com）だけ。Yahoo!オークションへは接続しない

本番環境での確認項目は [docs/features/release-readiness.md](docs/features/release-readiness.md) を参照してください。

本アプリケーションのドキュメントは以下より閲覧できます
https://wataruteduka1973.github.io/Systema/

## 🧭 プロジェクト構成・設計方針

- [AGENTS.md](AGENTS.md): 実装・検証・ドキュメント更新の進め方
- [docs/PROJECT.md](docs/PROJECT.md): 全体構成、機能別ドキュメントへのリンク、現行の製品方針
- [docs/architecture.md](docs/architecture.md): スクレイピング境界を含むアーキテクチャ
- `docs/features/`: 機能ごとの仕様・所有権・関連ファイル
- `docs/decisions/`: ADR（設計決定記録）
- `docs/plans/`: ロードマップと調査・検証の記録

## 🤝 貢献
バグ報告や機能リクエストは [GitHub Issues](https://github.com/wataruteduka1973/Systema/issues) へ。  
ご質問は [agtmpwd992@gmail.com](mailto:agtmpwd992@gmail.com)まで
