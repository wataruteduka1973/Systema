# Testing

## Test structure

- `tests/unit/`: 外部I/Oを使用しないドメイン・パーサーの単体テスト
- `tests/integration/`: Django、DB、API契約の結合テスト
- `tests/e2e/`: 起動済みアプリケーションを対象にするE2Eテスト
- `tests/fixtures/yahoo/`: representative HTML fixtures for external HTML changes

## Local verification

A0.5/6の設計受入例は[ADR 0003](decisions/0003-market-identity-and-observation-contract.md)と
[ADR 0004](decisions/0004-money-fx-and-evaluation-contract.md)に記録する。
文書変更時は相対リンクと計算例を確認する。新Money/FX・観測DBの実行試験は実装時に追加し、
ADRの存在を試験成功とみなさない。A0.7では既存JPY、所有者、保存失敗、Web/CLI同条件、
再送と通知の重複、検索/watch動線をSQLite/PostgreSQL/CIで照合する。

通常の開発では、変更差分から必要なテストだけを選択する。

```bash
python manage.py verify
python manage.py verify --feature market-search
python manage.py verify --feature core-contracts
```

`core-contracts`はA0境界のWeb/CLI保存結果一致、所有者、失敗run、保存原子性、
保存条件、Yahoo Provider、JPY計算、同時通知重複、検索/watchブラウザ動線をまとめる。PostgreSQLでは既存の
`scripts/Invoke-Systema.ps1 verify --feature core-contracts`を使い、pytest用DBで実行する。
本番DBに障害を注入しない。2026-10-11から再送・同時実行契約
（`test_search_resend_contract.py`、PostgreSQLの同時実行ケースはSQLiteではskip）と
検索・ウォッチのブラウザ動線（`tests/e2e/test_target_search_watch_browser.py`）を含む。
SQLiteのテストDBはプロセスごとの一時ファイルを使う。in-memoryではlive serverが
1接続を共有し、並行リクエストでE2Eが不安定になるため。
スイート通過は新しいObservation取得全体の冪等性（`acquisition_id`、X1で実装）を意味しない。

Phase 8: `python manage.py verify --feature admin-monitoring` includes the staff
dashboard browser workflow. If Windows/OneDrive denies reuse of the default temp
directory, pass `--basetemp=C:/tmp/systema-phase8-verify` (a dedicated disposable
test directory). This option changes only pytest's temporary directory.

`verify`は成功時に各検査の要約だけを表示し、失敗時に限り末尾40行を表示する。
通常実行と機能単位実行では`slow`を除外する。

全体テストはPhase完了時またはCIでのみ実行する。

```bash
python manage.py verify --full
```

`--full`はCIの「Lint and type check」ジョブと同じく、リポジトリ全体の`ruff check .`、
`black --check Main System_Config tests`、`mypy`を実行してから全テストを実行する。
通常実行と機能単位実行のruff/blackは変更ファイルだけを対象にし、mypyは実行しない。
過去にローカルの`verify --full`が通ってもCIのmypyで失敗した原因はこの差だったため、
CIの検査を増やすときは`full_quality_commands`も同時に更新する。
`verify`の子プロセスからは`DJANGO_SETTINGS_MODULE`を除く。`manage.py`が設定する本番用設定が残ると、
pytestが`pyproject.toml`の`System_Config.test_settings`ではなく本番設定でテストを実行してしまうため。

Coverageを含むCI相当の実行（E2EはCIの別ジョブで実行する）:

```bash
coverage run -m pytest -m "not e2e"
coverage report
```

### CI構成（`.github/workflows/ci.yml`）

- 実行契機: `main`へのpush、すべてのPull Request、手動実行。PRブランチへのpushで
  push/pull_requestの二重実行をしない。同じrefの古い実行は新しいpushで取り消す。
- Tests: PostgreSQL 18で`-m "not e2e"`を実行する。ブラウザーを持たないため、E2Eを含めない。
- E2E Tests: Playwrightのchromium headless shellを取得して`-m e2e`だけを実行する。
- Linux container: シェルスクリプトを検査し、Docker Composeの一式を起動して`smoke-test.sh`を実行する。
- Documentation: Sphinxを警告をエラーとしてビルドする。
- PlaywrightはCI・ローカル・クラウドセッションで同じ版になるよう`requirements-dev.txt`で固定する。
  1.56.0はクラウドイメージ同梱のChromium（revision 1194）に対応する。

## E2E browser testing (pytest-playwright)

E2Eテストは、起動済みのDjangoアプリケーションに対してPlaywright同期APIでブラウザー自動化を行う。
主な検証内容:

- ログインと初期表示
- トップページのおすすめ・市場の動き、相場検索、相場分析、ターゲット分析、ウォッチリスト
- 出品からの販売結果確定、販売実績分析
- 管理者モニタリング、保存検索の取得状況
- 通知の未読フィルター
- 個別・一括既読操作
- ユーザー間の所有者分離
- 390pxモバイルビューポートでのレスポンシブレイアウト
- JavaScriptコンソールエラー検出
- 通知なし時の空状態表示
- 外部通信（Yahoo! Auctionsへのアクセス）がないこと
- アラート条件の作成・編集・削除と所有者分離

`test_guide_screenshots.py`と`test_document_screenshots.py`は画像を作るためのもので、出力先の環境変数を指定しない限りskipする。

### 前提条件

1. **SQLiteテストDB**: E2Eテストは本番DB接続なし。環境変数 `DB_ENGINE=sqlite` で隔離。
2. **Chromiumブラウザー**: Playwright経由でインストール・管理。
3. **外部通信**: 画面が読み込む外部ホストは `fonts.googleapis.com`、`fonts.gstatic.com`（Google Fonts）だけ。`test_notifications_browser.py` はこれと `localhost`、`127.0.0.1` 以外へのリクエストを失敗にする。
   - Yahooからの取得は、HTTP取得の境界でfixtureや生成データへ差し替える。
   - URLとホスト名をエラー出力に含める。
4. **ユーザー・通知フィクスチャ**: 各テストメソッドで独立したテストユーザーと通知を作成。

### Windows実行

```powershell
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
$env:DB_ENGINE = "sqlite"
pytest tests/e2e/test_notifications_browser.py -v
```

すべてのE2Eテストを実行:

```powershell
pytest -m e2e -v
```

アラートの絞り込み検証は`python manage.py verify --feature alerts`、保存済みデータだけの手動評価は`python manage.py run_alerts --evaluate-only`を使用する。

GitHub Actionsではヘッドレス実行だけを行うため、E2Eジョブは
`python -m playwright install --with-deps --only-shell chromium` でPlaywrightの
chromium headless shellとOS依存パッケージを取得する。

### 設定ファイル

- `tests/e2e/conftest.py`: Windowsの非同期イベントループ設定、`db_for_e2e`フィクスチャ
- `tests/conftest.py`: e2e マーカー自動付与

### テスト安定性

- Playwrightの待機機構（`wait_for()`、`wait_for_load_state()`）を使用。任意の `time.sleep()` は回避。
- セレクターは既存のid/class/roleを優先し、テキスト部分一致のみに依存しない。
- テスト間でログイン状態やDBデータを共有しない。

## Windows Python execution

PowerShellではプロジェクトルートで `. .\.venv\Scripts\Activate.ps1` を実行してから
`python` を使用する。有効化しない場合は `.\.venv\Scripts\python.exe` を直接指定できる。

Codexの制限付き実行で仮想環境が起動に失敗しても、環境の破損とは限らない。
`pyvenv.cfg` のPython本体へのアクセス制限を確認し、許可された実行環境で
`--version` と `-m pip check` を試してから再作成を判断する。
通常実行で起動できる環境を削除・再作成しない。

PostgreSQLを使うDjangoコマンドには、同じシェルで `DB_NAME`、`DB_USER`、
`DB_PASSWORD` の設定が必要。これらの不足はPythonの起動失敗とは別問題であり、
認証情報をソースや検証ログへ記録しない。

### Local PostgreSQL credentials (Windows)

初回だけ、プロジェクトルートの対話PowerShellで実行する:

```powershell
.\scripts\Set-SystemaDatabase.ps1
```

DB名の既定値は既存起動スクリプトと同じ `Yahuoku_analyze_DB`。
別の接続先には `-DatabaseName`、`-DatabaseHost`、`-DatabasePort` を指定する。
表示される入力欄にPostgreSQLユーザー名・パスワードを入力する。
パスワードはWindows DPAPIで暗号化し、Git対象外の `.local/database.clixml` に保存する。
同じWindowsユーザー・端末で利用する。別端末へのコピー時やパスワード変更時は再設定する。
`run_systema.bat` も同じ保存内容を読み込むため、保存後はサーバー起動時にユーザー名・パスワードを入力しない。未保存のまま起動して入力した場合は、DB接続を確認した後に保存するかを尋ねる（`Set-SystemaDatabase.ps1 -FromEnvironment`）。

以後は仮想環境の有効化なしで実行できる:

```powershell
.\scripts\Invoke-Systema.ps1 check_database --require-standard --require-systema
.\scripts\Invoke-Systema.ps1 showmigrations Main
.\scripts\Invoke-Systema.ps1 verify --feature notifications
.\scripts\Invoke-Systema.ps1 runserver 127.0.0.1:8000 --insecure
```

ラッパーは既存のプロセス環境変数を優先し、不足分だけ保存設定で補う。
実行後は元の環境変数へ戻し、Pythonの終了コードを返す。
設定・起動だけでDB作成、マイグレーション、パッケージ更新は行わない。
Codexから実行する場合も、Python本体へのアクセスが許可された実行環境が必要。

## Fixture strategy

Fixtures should cover representative HTML states such as:

- valid listing
- missing price
- missing bid count
- unexpected item shape
- page structure drift that can break selectors

## Regression guidance

When Yahoo changes its page structure, the failure should be detectable at the parser layer before it reaches the application API.

This keeps the troubleshooting path short:

- fixture fails
- parser logic is inspected
- targeted fix is applied
- targeted test confirms the fix
