# PostgreSQLスキーマ構築手順

対象DDL: `sql/postgresql/001_systema_schema.sql`

> 通常は、この手順は不要です。空のPostgreSQLデータベースで`python manage.py migrate`を実行すれば、すべてのテーブルが作成されます。`run_systema.bat`、`run_systema.sh`、Docker Composeもこの方法を使います。以下は、初期の5テーブルをDDLで手動作成する必要がある場合だけ使います。

## 方針

認証、権限、セッション、管理画面、マイグレーション履歴などのDjango標準テーブルは、利用するDjangoバージョン自身に作成させます。DDLはSystemaの`Main`アプリの初期5テーブル（マイグレーション`0009`時点）だけを作成します。保存検索、在庫・出品・販売、アラート、通知などのテーブルと列は、後続のマイグレーションで追加します。

このDDLは`0009`時点のモデルとの互換性を優先しています。そのため、既存仕様の`Main_scraping.SearchDay`と`Bidding`はPostgreSQLでも`text`、旧来の大文字フィールド名も引用符付きで維持しています。これらの型変更はデータ移行後に別マイグレーションとして実施します。

## 前提

- PostgreSQL 16以上
- UTF-8データベース
- アプリケーション専用ユーザー
- DjangoからPostgreSQLへ接続できる設定
- DDL適用前のバックアップ

## 1. PostgreSQL接続環境変数

同じPowerShellウィンドウで、実際の値を設定します。パスワードをソース、DDL、Git、チャットへ記録しないでください。

```powershell
$env:DB_ENGINE = "postgresql"
$env:DB_NAME = "Yahuoku_analyze_DB"
$env:DB_USER = "systema_app"
$env:DB_PASSWORD = Read-Host "PostgreSQL password"
$env:DB_HOST = "localhost"
$env:DB_PORT = "5432"
$env:DB_SSLMODE = "prefer"
```

ローカルSQLiteへ切り替える場合は`DB_ENGINE=sqlite`を明示します。本番では`DB_SSLMODE=require`以上を使用し、サーバー証明書を検証できる環境では`verify-full`を推奨します。

## 2. ドライバーと接続確認

```powershell
python -m pip install -r requirements.txt
python manage.py check_database
```

診断コマンドは接続先、バックエンド、サーバーバージョン、テーブル数だけを表示し、パスワードは表示しません。

## 適用順

1. 空のPostgreSQLデータベースと専用ユーザーを作成します。
2. 上記の環境変数を設定し、接続を確認します。
3. Djangoの`contenttypes`、`auth`、`admin`、`sessions`マイグレーションを適用します。
4. Django標準テーブルを診断します。
5. DDLを1回だけ適用します。
6. `Main`の`0009`までを実行済みとして記録します。
7. `python manage.py migrate`で`0010`以降を適用します。
8. Systemaテーブルとマイグレーション状態を確認します。

例:

```powershell
python manage.py migrate contenttypes
python manage.py migrate auth
python manage.py migrate admin
python manage.py migrate sessions
python manage.py check_database --require-standard

$env:PGPASSWORD = $env:DB_PASSWORD
psql --host $env:DB_HOST --port $env:DB_PORT --username $env:DB_USER --dbname $env:DB_NAME --set ON_ERROR_STOP=1 --file sql/postgresql/001_systema_schema.sql
Remove-Item Env:PGPASSWORD

python manage.py migrate Main 0009 --fake
python manage.py migrate
python manage.py check_database --require-standard --require-systema
python manage.py showmigrations
python manage.py migrate --plan
```

`--fake`は、DDLで実テーブルを作成した後に限って使用します。DDLが途中失敗した場合や、既存テーブルの構造がDDLと一致しない場合に実行してはいけません。

`psql`がエラーなしで5テーブルを表示する前に`migrate Main 0009 --fake`へ進んではいけません。`check_database --require-systema`は後続のマイグレーションが作るテーブルも確認するため、`migrate`の後に実行します。PowerShellへコマンドを1行ずつ貼り付ける場合、`throw`の後も次の行を手動実行できてしまうため、エラー発生時点で作業を止めてください。

DDLの日本語既定値は、Windows版`psql`のSJIS/UTF-8差異に影響されないPostgreSQL Unicodeエスケープ表記を使用しています。

`python manage.py migrate`を引数なしでDDLより先に実行すると、`Main`テーブルもDjangoが作成します。その場合はDDLを実行せず、Djangoマイグレーション方式へ統一してください。

## 環境変数一覧

| 変数 | PostgreSQL時 | 既定値 |
|---|---:|---|
| `DB_ENGINE` | 任意 | `postgresql` |
| `DB_NAME` | 必須 | SQLiteを明示した場合は`db.sqlite3` |
| `DB_USER` | 必須 | なし |
| `DB_PASSWORD` | 必須 | なし |
| `DB_HOST` | 任意 | `localhost` |
| `DB_PORT` | 任意 | `5432` |
| `DB_SSLMODE` | 任意 | `prefer` |
| `DB_CONN_MAX_AGE` | 任意 | `60`秒 |

## DDLが作るテーブル

| テーブル | 用途 |
|---|---|
| `Main_errorlog` | アプリケーションエラー |
| `Main_searchrun` | 所有者単位の検索実行 |
| `Main_scraping` | 検索で取得した商品 |
| `Main_searchwordlog` | 検索語履歴 |
| `Main_watchitem` | ウォッチ商品 |

外部キーは`auth_user`、`Main_searchrun`へ設定されます。ウォッチURLの一意性は、ログインユーザーと匿名セッションで別々の部分ユニークインデックスにより保証されます。

## SQLiteデータの移行

すべてのマイグレーションを適用した空のPostgreSQLに限り、専用コマンドで既存SQLiteデータを移します。元のSQLiteと移行先は、どちらも同じバージョンのSystemaで最新のマイグレーションまで適用しておきます。未適用が残っていないことは、それぞれの接続設定で`python manage.py migrate --check`を実行して確認します。

移行するデータ:

- ユーザー、グループ
- 保存検索、所有者を確認できる検索実行と、その検索結果の商品、検索語
- 所有者を確認できるウォッチ商品と、その価格履歴・購入判断
- 仕入れ費用の設定、在庫、出品とその観測履歴、販売実績
- アラートルール、通知

移行しないデータは、出力時に`excluded`、投入時に`not migrated`として件数を表示します（0件も表示します）。内容はSQLiteバックアップだけに残ります。

| 表示名 | 内容 |
|---|---|
| `ownerless_search_runs`、`ownerless_search_words`、`ownerless_watch_items` | 所有者不明のデータ |
| `ownerless_search_run_items` | 所有者不明の検索実行に属する商品 |
| `ownerless_watch_price_snapshots`、`ownerless_watch_purchase_decisions`、`ownerless_watch_alert_rules` | 所有者不明のウォッチ商品に属するデータ |
| `legacy_unlinked_items` | 検索実行に連結されていない旧商品 |
| `unlinked_inventory_watch_items` | 在庫は移行し、所有者不明のウォッチ商品への参照だけを外した件数 |
| `error_logs`、`auth_throttles`、`sessions`、`admin_log_entries` | エラーログ、認証試行の制限状態、ログインセッション、管理画面の操作履歴 |

セッションを移行しないため、移行後は全員が再ログインします。

### 1. SQLiteを停止してバックアップ・出力する

書き込み中の不一致を避けるため、開発サーバーやデータ取得処理を停止します。SQLiteを接続先にした新しいPowerShellで実行してください。出力先は既存ファイルを上書きしません。

```powershell
$env:DB_ENGINE = "sqlite"
$migrationDir = "C:\SystemaMigration"
New-Item -ItemType Directory -Force -Path $migrationDir
Copy-Item -LiteralPath .\db.sqlite3 -Destination "$migrationDir\db-before-postgresql.sqlite3"

python manage.py export_postgresql_data `
  --sqlite-backup "$migrationDir\db-before-postgresql.sqlite3" `
  --output "$migrationDir\systema-data.json"
```

コマンドは稼働SQLiteとバックアップのSHA-256が同一であることを確認し、`systema-data.json.manifest.json`へ出力ファイルのハッシュ、移行対象件数、除外件数を記録します。件数が事前調査と一致しない場合は投入へ進まないでください。

### 2. 空のPostgreSQLへ原子的に投入する

PostgreSQL環境変数を設定した別のPowerShellで実行します。投入先のユーザー、グループ、移行対象のSystemaテーブル、エラーログのいずれかにデータがある場合、コマンドは処理を拒否します。

```powershell
python manage.py migrate --check
python manage.py check_database --require-standard --require-systema
python manage.py import_postgresql_data "C:\SystemaMigration\systema-data.json"
```

投入処理は次を1トランザクションで行います。

1. manifestとfixtureのSHA-256を照合
2. 参照先が先になる順に、移行対象の全データを投入
3. テーブル別件数をmanifestと照合
4. 所有者不明・二重所有・未連結商品と、別のユーザーのデータへの参照（保存検索、ウォッチ商品、在庫、出品）がないことを確認
5. PostgreSQLのIDシーケンスを最大IDへ調整

どれかが失敗すると投入全体がロールバックされます。以前のバージョンで出力したファイル（`format_version`が1）は投入できないため、出力からやり直してください。

### 3. 投入後確認

```powershell
python manage.py check_database --require-standard --require-systema
python manage.py check
python manage.py showmigrations Main
```

画面ではログイン、検索履歴、検索結果詳細、検索語履歴、保存検索、ウォッチリスト、在庫・出品、販売実績、アラートルール、通知をユーザーごとに確認します。匿名セッションのデータはセッションキー付きで移しますが、セッション自体は移行しないため、画面からは再参照できません。必要な匿名データは、出力前にログインして引き継いでください。

## ロールバック

DDL全体はトランザクション内で実行されます。途中で失敗した場合、5テーブルの作成はまとめてロールバックされます。適用後に削除する場合は、対象データベースとバックアップを確認してから、依存順に別の明示的なロールバックスクリプトを用意してください。
