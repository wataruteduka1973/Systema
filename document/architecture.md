# アーキテクチャ

## 構成

- `Main/views/urls.py`: HTML画面を返すビュー
- `Main/views/api.py`: HTTPリクエストの検証とJSONエンドポイント
- `Main/views/utils.py`: 従来からの検索・保存処理（新しい処理はサービス層へ置く）
- `Main/services/`: 市場検索、ターゲット分析、ウォッチリスト、仕入れ予算、出品・販売実績、商品ページの自動更新、アラート、通知、スケジューラーなどのアプリケーション処理
- `Main/domain/`: 商品状態の判定、買い時判定、利益計算、取得スケジュールなどの規則
- `Main/infrastructure/marketplaces/`: Yahoo!オークションへの取得（URL組み立て、再試行、検証）
- `Main/scraping/`: Yahoo!オークションHTMLの抽出と正規化
- `Main/models/`: 検索実行・取得結果、保存検索、ウォッチ、在庫・出品・販売記録、アラート、通知、エラーログ
- `Main/management/commands/`: `run_alerts`（保存検索の取得とアラート判定）、`refresh_listings`（ウォッチ商品と出品の商品ページの更新）、`run_alert_scheduler`（専用プロセスでの定期実行）、`verify`（検査一式）、`check_database`・`check_release`（診断）、`prune_error_logs`（古いエラーログの削除）、`export_postgresql_data`・`import_postgresql_data`（SQLiteからの移行）
- `Main/templates/`, `Main/static/`: Djangoテンプレート、JavaScript、CSS、画像
- `System_Config/`: Django設定とルーティング

## データフロー

1. ブラウザが `/taskle/` 配下の画面を開きます。
2. JavaScriptがJSONエンドポイントへ検索条件や操作を送信します。
3. APIビューが入力と所有者を検証し、サービス層へ処理を委譲します。
4. 外部検索はマーケットプレイスの取得層がHTMLを取得し、パーサーが共通形式へ正規化します。
5. 検索結果は検索実行（`SearchRun`）ごとに保存し、pandasで統計・予想を計算します。
6. JSONを受け取ったフロントエンドが表・カード・グラフを更新します。

## 定期実行

`run_systema.bat` または `run_systema.sh` で起動したサーバーの中で、アプリ内スケジューラーが次の2つを実行します。Docker Composeでは専用の `scheduler` サービスが同じ処理を行います。

- `manage.py run_alerts`（1時間ごと）: 保存検索を設定した頻度（1・6・24時間）で取得し、アラートを判定します。失敗した場合は1時間後に再試行します。
- `manage.py refresh_listings`（10分ごと）: ウォッチ商品と自分の出品のうち、更新時期になったものの商品ページを取得します。終了が近いほど間隔が短くなります。

同時に2つのジョブは動かず、時間の上限を超えると打ち切ります。

## 保守境界

- 外部HTMLの変更は取得層とパーサーに閉じ込め、APIの応答形式や分析処理へ波及させません。
- 保存検索、取得結果、ウォッチ、在庫・出品・販売記録、アラート、通知は所有者ごとに分け、他の利用者のデータは扱いません。
- 公開APIの項目を変更するときは、フロントエンドとテストも同時に更新します。
