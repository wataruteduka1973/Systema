// いまの相場と30日後の見込み。相場分析画面の両方のタブ（検索履歴・新しいキーワード）から呼び出す。
(function () {
    const CONDITION_ORDER = ['regular', 'new', 'used', 'junk', 'unknown', 'all'];
    let segments = [];
    let chart = null;

    const byId = id => document.getElementById(id);

    function yen(value) {
        return value != null && Number.isFinite(Number(value)) ? `${Number(value).toLocaleString()}円` : '—';
    }

    function yenRange(range) {
        return range && range.length === 2 ? `${Number(range[0]).toLocaleString()}〜${yen(range[1])}` : '—';
    }

    function signedPercent(value) {
        return `${value > 0 ? '+' : ''}${value}%`;
    }

    function element(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text != null) node.textContent = text;
        return node;
    }

    // 指定キーワードの落札データを取得して分析を描画する。成功時は結果、失敗時は null を返す。
    async function run(keyword) {
        const progress = byId('predictionProgress');
        progress.hidden = false;
        try {
            const response = await fetch(`/taskle/prediction_market?${new URLSearchParams({ keyword })}`);
            if (!response.ok) throw await window.SystemaFeedback.responseError(response, '相場予想に失敗しました');
            const result = await response.json();
            if (result.error) throw new Error(result.error);
            segments = result.segments || [];
            byId('predictionKeyword').textContent = `：${keyword}`;
            byId('predictionSection').hidden = false;
            fillScopes(result.scope);
            fillConditions(result.condition);
            render();
            return result;
        } catch (error) {
            console.error('相場予想エラー:', error);
            window.SystemaFeedback.errorFrom(error, '相場予想に失敗しました');
            return null;
        } finally {
            progress.hidden = true;
        }
    }

    function hide() {
        byId('predictionSection').hidden = true;
    }

    function option(value, label) {
        const node = element('option', '', label);
        node.value = value;
        return node;
    }

    function fillScopes(selected) {
        const scopes = new Map(segments.map(segment => [segment.scope, segment.scopeLabel]));
        const select = byId('segmentScope');
        select.replaceChildren(...[...scopes].map(([value, label]) => option(value, label)));
        select.value = selected;
        byId('segmentScopeField').hidden = scopes.size < 2;
    }

    // 選んだカテゴリに十分な落札がある状態だけを選択肢にする。
    function fillConditions(selected) {
        const available = segments
            .filter(segment => segment.scope === byId('segmentScope').value)
            .sort((a, b) => CONDITION_ORDER.indexOf(a.condition) - CONDITION_ORDER.indexOf(b.condition));
        const select = byId('segmentCondition');
        select.replaceChildren(...available.map(segment =>
            option(segment.condition, `${segment.conditionLabel}・${segment.quality.sampleCount}件`)));
        select.value = available.some(segment => segment.condition === selected)
            ? selected : available[0].condition;
    }

    function selectSegment(scope, condition) {
        byId('segmentScope').value = scope;
        fillConditions(condition);
        render();
    }

    function currentSegment() {
        return segments.find(segment => segment.scope === byId('segmentScope').value
            && segment.condition === byId('segmentCondition').value);
    }

    function render() {
        const segment = currentSegment();
        updateSummary(segment);
        updateChart(segment);
        updateComparison(segment);
        updateBacktest(segment.backtest);
        const { quality, period } = segment;
        byId('predictionQuality').textContent = `${period[0]}〜${period[1]}の落札${quality.sampleCount}件を分析`
            + `（極端な価格${quality.outlierCount}件を除外）。人気商品は期間全体から間引いて取得します。送料は分かる場合だけ加えています。`;
    }

    function card(label, value, note, extraClass = '') {
        const column = element('div', 'col-12 col-sm-6 col-xl-3');
        const box = element('div', `analysis-card ${extraClass}`.trim());
        box.append(element('div', 'text-muted small', label), element('div', 'value', value),
            element('div', 'small text-muted', note));
        column.append(box);
        return column;
    }

    function updateSummary(segment) {
        const { change, reliability, backtest } = segment;
        const held = backtest.points.filter(point => point.withinInterval).length;
        const rangeNote = backtest.windowCount >= 3
            ? `過去の検証では${backtest.windowCount}回中${held}回、この幅に収まりました`
            : '検証できる過去のデータが少ないため、目安です';
        byId('predictionSummary').replaceChildren(
            card('いまの相場', yen(segment.currentMedian),
                `多くは${yenRange(segment.typicalRange)}（直近${segment.recentCount}件）`, 'analysis-card-main'),
            card('30日後の見込み', yenRange(segment.prediction_interval), rangeNote),
            card('約3か月前との比較', change ? signedPercent(change.percent) : '—',
                change ? `約3か月前は${yen(change.previousMedian)}` : '比べられる落札が足りません'),
            card('予想の信頼度', reliability.label, reliability.reason, `reliability-${reliability.level}`)
        );
    }

    const DAY = 86400000;
    const toTime = date => new Date(`${date}T00:00:00`).getTime();
    const formatDay = time => new Date(time).toLocaleDateString('ja-JP', { month: 'numeric', day: 'numeric' });

    function updateChart(segment) {
        if (!window.Chart) return;
        const weeks = segment.weekly_trends;
        const latest = toTime(segment.period[1]);
        const future = latest + 30 * DAY;
        const at = key => weeks.map(week => ({ x: Math.min(toTime(week.date) + 3 * DAY, latest), y: week[key] }));
        const forecast = value => [{ x: latest, y: segment.currentMedian }, { x: future, y: value }];
        const [low, high] = segment.prediction_interval;
        const band = { pointRadius: 0, borderWidth: 0, tension: 0 };
        const canvas = byId('predictionChart');
        canvas.setAttribute('aria-label', `週ごとの落札価格の推移。いまの相場は${yen(segment.currentMedian)}、30日後の見込みは${yenRange([low, high])}`);
        if (chart) chart.destroy();
        chart = new Chart(canvas.getContext('2d'), {
            type: 'line',
            data: {
                datasets: [
                    { ...band, label: '下位25%', data: at('q1') },
                    { ...band, pointStyle: 'rect', label: '多くの落札価格（中央50%）', data: at('q3'), backgroundColor: 'rgba(47,143,120,.18)', fill: '-1' },
                    { pointStyle: 'circle', label: '週ごとの中央値', data: at('median'), borderColor: '#2f8f78', backgroundColor: '#2f8f78', pointRadius: 3, tension: 0 },
                    { ...band, label: '見込み下限', data: forecast(low) },
                    { ...band, pointStyle: 'rect', label: '30日後の見込み範囲', data: forecast(high), backgroundColor: 'rgba(194,83,44,.2)', fill: '-1' },
                    { label: '見込みの中心', data: forecast(segment.predicted_price), borderColor: '#c2532c', backgroundColor: '#c2532c', borderDash: [6, 4], pointRadius: [0, 5] }
                ]
            },
            options: {
                responsive: true, maintainAspectRatio: false,
                interaction: { mode: 'nearest', axis: 'x', intersect: false },
                scales: {
                    x: { type: 'linear', min: at('median')[0].x - DAY, max: future + DAY, ticks: { callback: formatDay, maxTicksLimit: 8, maxRotation: 0 }, title: { display: true, text: '落札日' } },
                    y: { ticks: { callback: value => `${value.toLocaleString()}円`, maxTicksLimit: 7 } }
                },
                plugins: {
                    legend: { position: 'top', labels: { usePointStyle: true, filter: item => !['下位25%', '見込み下限'].includes(item.text) } },
                    tooltip: {
                        filter: item => ['週ごとの中央値', '見込みの中心'].includes(item.dataset.label),
                        callbacks: {
                            title: items => items.length ? formatDay(items[0].parsed.x) : '',
                            label: context => {
                                if (context.dataset.label === '見込みの中心') {
                                    return context.dataIndex ? `30日後の見込み: ${yenRange([low, high])}` : `いまの相場: ${yen(segment.currentMedian)}`;
                                }
                                const week = weeks[context.dataIndex];
                                return `中央値 ${yen(week.median)}（${yenRange([week.q1, week.q3])}・${week.count}件）`;
                            }
                        }
                    }
                }
            }
        });
    }

    function comparisonRow(segment, label, selected) {
        const row = element('tr', selected ? 'table-active' : '');
        const name = element('td');
        const button = element('button', 'btn btn-link btn-sm p-0 text-start', label);
        button.type = 'button';
        button.setAttribute('aria-pressed', String(selected));
        button.addEventListener('click', () => selectSegment(segment.scope, segment.condition));
        name.append(button);
        row.append(name, element('td', 'text-end', yen(segment.currentMedian)),
            element('td', 'text-end d-none d-sm-table-cell', yenRange(segment.typicalRange)),
            element('td', 'text-end', `${segment.quality.sampleCount}件`));
        return row;
    }

    function updateComparison(current) {
        byId('conditionComparison').replaceChildren(...segments
            .filter(segment => segment.scope === current.scope)
            .map(segment => comparisonRow(segment, segment.conditionLabel, segment === current)));
        const scopes = segments.filter(segment => segment.condition === current.condition);
        byId('scopeComparison').replaceChildren(...scopes
            .map(segment => comparisonRow(segment, segment.scopeLabel, segment === current)));
        byId('scopeComparisonPanel').hidden = new Set(segments.map(segment => segment.scope)).size < 2;
    }

    function updateBacktest(backtest) {
        byId('backtestSummary').textContent = backtest.available
            ? `過去${backtest.windowCount}回の検証で、実際の相場とのずれは平均${backtest.mape}%（${yen(backtest.mae)}）。`
                + `見込み範囲に入ったのは${backtest.points.filter(point => point.withinInterval).length}回でした。`
            : '';
        const warning = byId('backtestWarning');
        warning.textContent = backtest.warning;
        warning.hidden = !backtest.warning;
        byId('backtestTableArea').hidden = !backtest.available;
        byId('backtestRows').replaceChildren(...backtest.points.map(point => {
            const row = element('tr');
            row.append(...[point.cutoffDate, yen(point.predictedPrice), yenRange(point.predictedRange),
                yen(point.actualPrice), `${point.percentageError}%`,
                point.withinInterval ? '範囲内' : '範囲外'].map(value => element('td', '', value)));
            return row;
        }));
    }

    document.addEventListener('DOMContentLoaded', () => {
        byId('segmentScope').addEventListener('change', () => {
            fillConditions(byId('segmentCondition').value);
            render();
        });
        byId('segmentCondition').addEventListener('change', render);
    });

    // よく使われるキーワードを入力欄に追記するボタンを並べる。
    function loadPopularWords(input) {
        fetch('/taskle/get_popular_words?top=10')
            .then(response => response.json())
            .then(data => {
                const words = data.words || [];
                const area = document.getElementById('popularWordsBtnGroup');
                document.getElementById('popularWordsArea').hidden = !words.length;
                area.replaceChildren(...words.map(word => {
                    const button = document.createElement('button');
                    button.type = 'button';
                    button.className = 'btn btn-outline-primary btn-sm';
                    button.textContent = word;
                    button.addEventListener('click', () => {
                        input.value = input.value ? `${input.value} ${word}` : word;
                        input.focus();
                    });
                    return button;
                }));
            })
            .catch(error => console.error('Error fetching popular words:', error));
    }

    window.SystemaPrediction = { run, hide, loadPopularWords };
})();
