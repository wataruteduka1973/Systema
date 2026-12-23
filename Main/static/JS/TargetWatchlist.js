// ターゲット分析のウォッチリスト。状態（watchlistItems など）は Deep_Analysis_now.js が持ちます。

async function loadWatchlist() {
    const empty = document.getElementById('watchlistEmpty');
    try {
        const response = await fetch('/taskle/watchlist');
        if (response.status === 404) throw new Error('SERVER_RESTART_REQUIRED');
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const result = await response.json();
        empty.className = 'alert alert-secondary';
        empty.textContent = 'ウォッチ中の商品はありません。';
        watchlistItems = result.items || [];
        watchedByUrl = new Map(watchlistItems.map(item => [item.url, item]));
        renderFilteredWatchlist();
        if (currentData) updateTable(currentData);
    } catch (error) {
        console.error('ウォッチリスト取得エラー:', error);
        if (error.message === 'SERVER_RESTART_REQUIRED') {
            empty.className = 'alert alert-danger';
            empty.textContent = '更新前のサーバーが動作しています。Systemaを停止し、run_systema.batから再起動してください。';
        }
    }
}

function renderFilteredWatchlist() {
    const status = document.getElementById('watchStatusFilter')?.value ?? '';
    const priority = document.getElementById('watchPriorityFilter')?.value ?? '';
    const condition = document.getElementById('watchConditionFilter')?.value ?? '';
    const items = watchlistItems.filter(item =>
        (!status || item.lifecycleStatus === status) &&
        (priority === '' || String(item.priority) === priority) &&
        (!condition || item.condition === condition)
    );
    renderWatchlist(items);
}

async function addWatchItem(item) {
    const payload = {
        ...item,
        currentPrice: item.price,
        marketMedian: Math.round(item.marketMedian ?? currentMedianPrice),
        searchKeyword: document.getElementById('search').value.trim(),
    };
    try {
        const response = await fetch('/taskle/watchlist', {
            method: 'POST',
            headers: window.systemaCsrfHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify(payload),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
        await loadWatchlist();
    } catch (error) {
        console.error('ウォッチ登録エラー:', error);
        window.SystemaFeedback.error(`ウォッチリストへ追加できませんでした: ${error.message}`);
    }
}

async function removeWatchItem(itemId) {
    try {
        const response = await fetch(`/taskle/watchlist/${itemId}`, {
            method: 'DELETE',
            headers: window.systemaCsrfHeaders(),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
        await loadWatchlist();
    } catch (error) {
        console.error('ウォッチ解除エラー:', error);
        window.SystemaFeedback.error(`ウォッチを解除できませんでした: ${error.message}`);
    }
}

const LIFECYCLE_LABELS = { active: '追跡中', purchased: '購入済み', skipped: '見送り', ended: '終了', archived: 'アーカイブ' };
const OUTCOME_LABELS = { sold: '落札', unsold: '入札なしで終了' };
const PRIORITY_LABELS = { 1: '優先度 通常', 2: '優先度 高', 3: '最優先' };

function renderWatchlist(items) {
    const list = document.getElementById('watchlistCards');
    const empty = document.getElementById('watchlistEmpty');
    list.replaceChildren(...items.map(createWatchCard));
    list.hidden = !items.length;
    empty.style.display = items.length ? 'none' : 'block';
}

function createTag(text, className) {
    const tag = document.createElement('span');
    tag.className = `badge ${className}`;
    tag.textContent = text;
    return tag;
}

function createWatchCard(item) {
    const card = document.createElement('article');
    card.className = 'target-result-card watch-card';
    card.setAttribute('role', 'listitem');
    card.dataset.watchId = String(item.id);
    const listingUrl = safeListingUrl(item.url);

    const body = document.createElement('div');
    body.className = 'target-result-body';
    const tags = document.createElement('div');
    tags.className = 'target-result-tags';
    tags.append(
        item.outcome ? createTag(OUTCOME_LABELS[item.outcome] || '終了', 'bg-secondary') : createDecisionBadge(item.buyDecision),
        createConditionBadge(item),
        createTag(LIFECYCLE_LABELS[item.lifecycleStatus] || item.lifecycleStatus, 'text-bg-light border'),
    );
    if (PRIORITY_LABELS[item.priority]) tags.appendChild(createTag(PRIORITY_LABELS[item.priority], 'bg-warning text-dark'));
    if (item.category) tags.appendChild(createTag(item.category, 'text-bg-light border'));

    const name = document.createElement(listingUrl ? 'a' : 'span');
    name.className = 'target-result-name';
    name.textContent = item.name;
    name.title = item.name;
    if (listingUrl) {
        name.href = listingUrl;
        name.target = '_blank';
        name.rel = 'noopener noreferrer';
    }

    const priceRow = document.createElement('div');
    priceRow.className = 'target-result-price-row';
    const price = document.createElement('span');
    price.className = 'target-result-price';
    price.textContent = formatYen(item.currentPrice);
    const change = Number(item.priceChange) || 0;
    const chip = document.createElement('span');
    chip.className = `target-result-diff ${change < 0 ? 'is-below' : change > 0 ? 'is-above' : 'is-near'}`;
    chip.textContent = change ? `追加時から ${change > 0 ? '+' : '-'}¥${Math.abs(change).toLocaleString()}` : '追加時から変化なし';
    if (item.outcome === 'sold') {
        const final = document.createElement('span');
        final.className = 'target-result-shipping';
        final.textContent = '落札価格';
        priceRow.append(final);
    }
    priceRow.append(price, chip);

    const facts = document.createElement('dl');
    facts.className = 'target-result-facts';
    facts.append(
        createFact('追加時価格', formatYen(item.addedPrice)),
        createFact('相場中央値', item.marketMedian ? formatYen(item.marketMedian) : '不明'),
        createFact('入札', `${Number(item.bidding) || 0}件`),
    );

    const history = createHistorySummary(item.historyAnalysis);
    history.classList.add('watch-history-summary');

    body.append(tags, name, priceRow, facts, history);
    if (!item.outcome && item.buyDecision && item.buyDecision.reason) {
        const reason = document.createElement('p');
        reason.className = 'target-result-reason';
        reason.textContent = item.buyDecision.reason;
        body.appendChild(reason);
    }
    if (item.note) {
        const note = document.createElement('p');
        note.className = 'watch-note';
        note.textContent = item.note;
        body.appendChild(note);
    }
    const checked = document.createElement('p');
    checked.className = 'target-result-reason';
    checked.textContent = `最終確認 ${formatCheckedAt(item.lastCheckedAt)}${item.remainingTime && !item.endsAt ? `・確認時の残り ${item.remainingTime}` : ''}`;
    if (item.endsAt) {
        const ends = document.createElement('p');
        ends.className = 'target-result-reason';
        ends.textContent = `${new Date(item.endsAt) > new Date() ? '終了予定' : '終了'} ${formatCheckedAt(item.endsAt)}`;
        body.appendChild(ends);
    }
    body.appendChild(checked);
    if (item.refreshFailed && item.lifecycleStatus === 'active') {
        const failed = document.createElement('p');
        failed.className = 'target-result-reason text-danger';
        failed.textContent = '商品ページを取得できず、自動更新が遅れています。商品ページで状態を確認してください。';
        body.appendChild(failed);
    }

    const editor = document.createElement('details');
    editor.className = 'watch-editor';
    const summary = document.createElement('summary');
    summary.textContent = '判断を編集';
    editor.append(summary, createWatchEditor(item));
    body.appendChild(editor);

    const historyPanel = document.createElement('div');
    historyPanel.className = 'watch-history';
    historyPanel.hidden = true;
    historyPanel.setAttribute('aria-live', 'polite');
    body.appendChild(historyPanel);

    const actions = document.createElement('div');
    actions.className = 'target-result-actions';
    if (document.getElementById('purchaseBudgetEditor')) {
        const budgetButton = document.createElement('button');
        budgetButton.type = 'button';
        budgetButton.className = 'btn btn-sm btn-outline-success';
        budgetButton.textContent = '購入上限・利益';
        budgetButton.addEventListener('click', () => {
            window.openPurchaseBudget(item);
            document.getElementById('purchaseBudgetEditor').scrollIntoView({ behavior: 'smooth', block: 'start' });
        });
        actions.appendChild(budgetButton);
    }
    const historyButton = document.createElement('button');
    historyButton.type = 'button';
    historyButton.className = 'btn btn-sm btn-outline-primary';
    historyButton.textContent = '履歴';
    historyButton.setAttribute('aria-expanded', 'false');
    historyButton.addEventListener('click', () => toggleWatchHistory(item.id, historyPanel, historyButton));
    actions.appendChild(historyButton);
    const removeButton = document.createElement('button');
    removeButton.type = 'button';
    removeButton.className = 'btn btn-sm btn-outline-danger';
    removeButton.textContent = 'ウォッチ解除';
    removeButton.addEventListener('click', () => removeWatchItem(item.id));
    actions.appendChild(removeButton);

    card.append(createListingMedia(listingUrl, item.imageUrl), body, actions);
    return card;
}

function createHistorySummary(analysis) {
    const wrapper = document.createElement('div');
    if (!analysis || !analysis.observationCount) {
        wrapper.textContent = '分析材料不足';
        return wrapper;
    }
    const trend = document.createElement('div');
    trend.className = analysis.trend === 'down' ? 'text-success' : analysis.trend === 'up' ? 'text-danger' : '';
    trend.textContent = `${analysis.trendLabel}（${analysis.observationCount}回観測）`;
    wrapper.appendChild(trend);
    if (analysis.minimumPrice != null) {
        const minimum = document.createElement('small');
        minimum.className = 'd-block text-muted';
        minimum.textContent = `最安 ${Number(analysis.minimumPrice).toLocaleString()}円`;
        wrapper.appendChild(minimum);
    }
    if (analysis.marketDiscountRate != null) {
        const market = document.createElement('small');
        market.className = 'd-block text-muted';
        market.textContent = `相場比 ${analysis.marketDiscountRate >= 0 ? '-' : '+'}${Math.abs(analysis.marketDiscountRate)}%`;
        wrapper.appendChild(market);
    }
    return wrapper;
}

function createWatchEditor(item) {
    const wrapper = document.createElement('div');
    wrapper.className = 'd-grid gap-1';
    const priority = document.createElement('select');
    priority.className = 'form-select form-select-sm';
    [['0', '未設定'], ['1', '通常'], ['2', '高'], ['3', '最優先']].forEach(([value, label]) => {
        priority.add(new Option(label, value, false, String(item.priority) === value));
    });
    const status = document.createElement('select');
    status.className = 'form-select form-select-sm';
    [['active', '追跡中'], ['purchased', '購入済み'], ['skipped', '見送り'], ['ended', '終了'], ['archived', 'アーカイブ']].forEach(([value, label]) => {
        status.add(new Option(label, value, false, item.lifecycleStatus === value));
    });
    const note = document.createElement('textarea');
    note.className = 'form-control form-control-sm';
    note.rows = 2;
    note.maxLength = 2000;
    note.placeholder = '判断メモ';
    note.value = item.note || '';
    const category = document.createElement('input');
    category.type = 'text';
    category.className = 'form-control form-control-sm';
    category.maxLength = 100;
    category.placeholder = 'カテゴリ';
    category.value = item.category || '';
    const save = document.createElement('button');
    save.type = 'button';
    save.className = 'btn btn-sm btn-outline-secondary';
    save.textContent = '判断を保存';
    save.addEventListener('click', () => updateWatchItem(item.id, {
        priority: Number(priority.value),
        lifecycleStatus: status.value,
        note: note.value,
        category: category.value,
    }));
    wrapper.append(priority, status, category, note, save);
    return wrapper;
}

async function updateWatchItem(itemId, payload) {
    try {
        const response = await fetch(`/taskle/watchlist/${itemId}`, {
            method: 'PATCH',
            headers: window.systemaCsrfHeaders({ 'Content-Type': 'application/json' }),
            body: JSON.stringify(payload),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
        await loadWatchlist();
    } catch (error) {
        console.error('ウォッチ判断更新エラー:', error);
        window.SystemaFeedback.error(`判断結果を保存できませんでした: ${error.message}`);
    }
}

async function toggleWatchHistory(itemId, panel, button) {
    if (!panel.hidden) {
        panel.hidden = true;
        button.setAttribute('aria-expanded', 'false');
        return;
    }
    try {
        const response = await fetch(`/taskle/watchlist/${itemId}/snapshots`);
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
        const heading = document.createElement('strong');
        heading.textContent = `価格・入札履歴（${result.snapshots.length}件）`;
        const list = document.createElement('ul');
        list.className = 'mb-0 mt-1';
        result.snapshots.slice(-10).reverse().forEach(snapshot => {
            const entry = document.createElement('li');
            entry.textContent = `${formatCheckedAt(snapshot.observedAt)}: ${Number(snapshot.price).toLocaleString()}円・入札${snapshot.bidding}件`;
            list.appendChild(entry);
        });
        panel.replaceChildren(heading, list);
        panel.hidden = false;
        button.setAttribute('aria-expanded', 'true');
    } catch (error) {
        console.error('ウォッチ履歴取得エラー:', error);
        window.SystemaFeedback.error(`価格履歴を取得できませんでした: ${error.message}`);
    }
}

function formatCheckedAt(value) {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? 'N/A' : date.toLocaleString('ja-JP');
}
