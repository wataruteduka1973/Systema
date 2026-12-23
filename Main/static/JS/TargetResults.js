// ターゲット分析の結果カード。画像・価格・判定バッジはウォッチリストのカードでも使います。

function updateTable(data) {
    const list = document.getElementById('targetResults');
    list.replaceChildren(...data.map(createResultCard));
    document.getElementById('targetResultsHeader').hidden = false;
    document.getElementById('targetResultCount').textContent = `${data.length}件`;
    document.getElementById('targetResultsEmpty').hidden = data.length > 0;
}

// Same rule as the server (Main/domain/listing_image.py): only https Yahoo image hosts.
function safeImageUrl(value) {
    try {
        const url = new URL(value);
        return url.protocol === 'https:' && (url.hostname === 'yimg.jp' || url.hostname.endsWith('.yimg.jp')) ? url.href : '';
    } catch {
        return '';
    }
}

function safeListingUrl(value) {
    try {
        const url = new URL(value);
        return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : '';
    } catch {
        return '';
    }
}

function formatYen(value) {
    return value !== undefined && value !== null && value !== '' && Number.isFinite(Number(value))
        ? `¥${Math.round(Number(value)).toLocaleString()}` : '不明';
}

function formatShipping(fee) {
    if (fee === undefined || fee === null) return '送料不明';
    return Number(fee) === 0 ? '送料無料' : `＋送料${formatYen(fee)}`;
}

// 0 means no comparable sale; older snapshots have no per-item median at all.
function formatMarketMedian(item) {
    const median = item.marketMedian ?? currentMedianPrice;
    return Number(median) > 0 ? formatYen(median) : '不明';
}

function createFact(label, value) {
    const wrapper = document.createElement('div');
    const term = document.createElement('dt');
    term.textContent = label;
    const detail = document.createElement('dd');
    if (value instanceof Node) detail.appendChild(value);
    else detail.textContent = value;
    wrapper.append(term, detail);
    return wrapper;
}

// Image area shared by result and watchlist cards; a missing or failed image shows the placeholder.
function createListingMedia(listingUrl, rawImageUrl) {
    const media = document.createElement(listingUrl ? 'a' : 'div');
    media.className = 'target-result-media';
    if (listingUrl) {
        media.href = listingUrl;
        media.target = '_blank';
        media.rel = 'noopener noreferrer';
        media.tabIndex = -1;
        media.setAttribute('aria-hidden', 'true');
    }
    const placeholder = document.createElement('span');
    placeholder.className = 'target-result-placeholder';
    placeholder.textContent = '画像なし';
    media.appendChild(placeholder);
    const imageUrl = safeImageUrl(rawImageUrl);
    if (imageUrl) {
        const image = document.createElement('img');
        image.alt = '';
        image.loading = 'lazy';
        image.referrerPolicy = 'no-referrer';
        image.addEventListener('error', () => image.remove(), { once: true });
        image.src = imageUrl;
        media.appendChild(image);
    }
    return media;
}

function createResultCard(item) {
    const card = document.createElement('article');
    card.className = 'target-result-card';
    card.setAttribute('role', 'listitem');
    const listingUrl = safeListingUrl(item.url);

    const media = createListingMedia(listingUrl, item.imageUrl);

    const body = document.createElement('div');
    body.className = 'target-result-body';
    const tags = document.createElement('div');
    tags.className = 'target-result-tags';
    tags.append(createDecisionBadge(item.buyDecision), createConditionBadge(item));

    const name = document.createElement(listingUrl ? 'a' : 'span');
    name.className = 'target-result-name';
    name.textContent = item.name || '名称不明';
    name.title = item.name || '';
    if (listingUrl) {
        name.href = listingUrl;
        name.target = '_blank';
        name.rel = 'noopener noreferrer';
    }

    const priceRow = document.createElement('div');
    priceRow.className = 'target-result-price-row';
    const price = document.createElement('span');
    price.className = 'target-result-price';
    price.textContent = formatYen(item.price);
    const shipping = document.createElement('span');
    shipping.className = 'target-result-shipping';
    shipping.textContent = formatShipping(item.shippingFee);
    priceRow.append(price, shipping);
    const comparison = item.marketComparison || {};
    const undecided = item.buyDecision?.status === 'undecided';
    if (!undecided && comparison.differenceRate !== null && comparison.differenceRate !== undefined) {
        const rate = Number(comparison.differenceRate);
        const chip = document.createElement('span');
        chip.className = `target-result-diff is-${comparison.position || 'near'}`;
        chip.textContent = `相場比 ${rate > 0 ? '+' : ''}${rate.toFixed(1)}%`;
        priceRow.appendChild(chip);
    }

    const facts = document.createElement('dl');
    facts.className = 'target-result-facts';
    facts.append(
        createFact('入札', item.bidding !== undefined && item.bidding !== null ? `${item.bidding}件` : '不明'),
        createFact('残り時間', item.remainingTime || '不明'),
        createFact('比較する相場', formatMarketMedian(item)),
    );

    body.append(tags, name, priceRow, facts);
    if (item.buyDecision && item.buyDecision.reason) {
        const reason = document.createElement('p');
        reason.className = 'target-result-reason';
        reason.textContent = item.buyDecision.reason;
        body.appendChild(reason);
    }
    if (item.marketEvidence?.count) {
        const evidence = document.createElement('p');
        evidence.className = 'target-result-reason target-result-evidence';
        evidence.textContent = `相場の根拠：${item.marketEvidence.label}の落札${item.marketEvidence.count}件`;
        body.appendChild(evidence);
    }

    const actions = document.createElement('div');
    actions.className = 'target-result-actions';
    if (window.MarketComparison) {
        const compare = document.createElement('label');
        compare.className = 'target-result-compare';
        const selector = window.MarketComparison.createSelector(item);
        compare.append(selector.querySelector('input'), document.createTextNode('比較'));
        actions.appendChild(compare);
    }
    if (listingUrl) {
        const link = document.createElement('a');
        link.className = 'btn btn-sm btn-outline-secondary';
        link.href = listingUrl;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        link.textContent = '商品ページ';
        actions.appendChild(link);
    }
    const watch = createWatchButton(item);
    watch.classList.add('target-result-watch');
    actions.appendChild(watch);

    card.append(media, body, actions);
    return card;
}

function createConditionBadge(item) {
    const badge = document.createElement('span');
    const color = item.condition === 'junk' ? 'bg-danger'
        : item.condition === 'new' ? 'bg-success'
            : item.condition === 'used' ? 'bg-primary' : 'bg-secondary';
    badge.className = `badge ${color}`;
    badge.textContent = item.conditionLabel || '未分類';
    return badge;
}

function createDecisionBadge(decision) {
    const badge = document.createElement('span');
    const status = decision ? decision.status : 'insufficient';
    const color = status === 'strong_buy' ? 'bg-success'
        : status === 'buy' ? 'bg-primary'
            : status === 'consider' ? 'bg-warning text-dark'
                : status === 'undecided' ? 'text-bg-light border'
                    : status === 'caution' ? 'bg-danger' : 'bg-secondary';
    badge.className = `badge ${color}`;
    badge.textContent = !decision ? '判定材料不足'
        : status === 'undecided' ? decision.label : `${decision.label} (${decision.score})`;
    return badge;
}

function createWatchButton(item) {
    const button = document.createElement('button');
    button.type = 'button';
    const watched = watchedByUrl.get(item.url);
    button.className = watched ? 'btn btn-sm btn-outline-danger' : 'btn btn-sm btn-primary';
    button.textContent = watched ? 'ウォッチ解除' : 'ウォッチリストへ追加';
    button.addEventListener('click', () => watched ? removeWatchItem(watched.id) : addWatchItem(item));
    return button;
}
