let currentData = null; // null until the first result; the watchlist reload must not show an empty result.
let currentMedianPrice = 0;
let watchedByUrl = new Map();
let watchlistItems = [];

document.addEventListener("DOMContentLoaded", function () {

    const searchInput = document.getElementById('search');
    const searchForm = document.getElementById('targetSearchForm');

    searchForm?.addEventListener('submit', function (event) {
        event.preventDefault();
        TargetSearch();
    });

    // Enterキーで検索
    searchInput.addEventListener('keydown', function (e) {
        if (e.key === 'Enter') {
            e.preventDefault();
            TargetSearch();
        }
    });

    // 人気ワード取得・ボタン生成
    fetch('/taskle/get_popular_words?top=10')
        .then(res => res.json())
        .then(data => {
            const area = document.getElementById('popularWordsBtnGroup');
            area.innerHTML = '';
            (data.words || []).forEach(word => {
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'btn btn-outline-primary btn-sm';
                btn.textContent = word;
                btn.onclick = function () {
                    const searchInput = document.getElementById('search');
                    if (searchInput.value) {
                        searchInput.value += ' ' + word;
                    } else {
                        searchInput.value = word;
                    }
                    searchInput.focus();
                };
                area.appendChild(btn);
            });

        });

    loadWatchlist().then(openRequestedBudget);

});

// 市場検索の「仕入れ予算」から ?budget=<ウォッチID> で開かれたときは、その商品の試算を開く。
function openRequestedBudget() {
    const watchId = new URLSearchParams(window.location.search).get('budget');
    const editor = document.getElementById('purchaseBudgetEditor');
    const item = watchlistItems.find(entry => String(entry.id) === watchId);
    if (!watchId || !editor || !item) return;
    window.openPurchaseBudget(item);
    editor.scrollIntoView({ block: 'start' });
}
// 検索ボタンのクリックイベント
function TargetSearch() {
    const searchKeyword = document.getElementById("search").value.trim();
    if (!searchKeyword) {
        window.SystemaFeedback.warning('検索キーワードを入力してください');
        return;
    }
    const params = new URLSearchParams({
        keyword: searchKeyword,
        condition: document.getElementById('targetCondition')?.value || '',
        minimumPrice: document.getElementById('targetMinimumPrice')?.value || '0',
        maximumPrice: document.getElementById('targetMaximumPrice')?.value || '',
        excludedKeywords: document.getElementById('targetExcludedKeywords')?.value || '',
        endingWithinMinutes: document.getElementById('targetEndingWithinMinutes')?.value || '',
        sortOrder: document.getElementById('targetSortOrder')?.value || 'default',
    });

    const spinner = document.getElementById('searchSpinner');
    const button = document.getElementById('button-search');
    const buttonLabel = document.getElementById('searchButtonLabel');
    if (button.disabled) return;
    const originalButtonLabel = buttonLabel.textContent;
    spinner.style.display = 'inline-block';
    buttonLabel.textContent = '検索・分析中...';
    button.disabled = true;
    const savedSearchPromise = window.saveTargetSearchConditions
        ? window.saveTargetSearchConditions(document.getElementById('targetSearchForm'))
        : Promise.resolve(null);
    savedSearchPromise
        .then(savedSearch => fetch(
            savedSearch
                ? `/taskle/api/v1/saved-searches/${savedSearch.id}/run`
                : `/taskle/complex_market_data?${params.toString()}`,
            savedSearch
                ? { method: 'POST', headers: window.systemaCsrfHeaders() }
                : undefined,
        ))
        .then(response => {
            if (!response.ok) {
                // Keep the form and current results; show the server's message in the page.
                return window.SystemaFeedback.responseError(response, '検索に失敗しました').then(error => { throw error; });
            }
            return response.json();
        })
        .then(result => window.renderTargetAnalysisResult(result))
        .catch(error => {
            console.error('検索エラー:', error);
            if (error.message === 'SERVER_RESTART_REQUIRED') {
                window.SystemaFeedback.error('更新前のサーバーが動作しています。Systemaを停止し、run_systema.batから再起動してください。');
            } else {
                window.SystemaFeedback.errorFrom(error, '検索に失敗しました');
            }
        })
        .finally(() => {
            spinner.style.display = 'none';
            buttonLabel.textContent = originalButtonLabel;
            button.disabled = false;
        });
}

window.renderTargetAnalysisResult = function (result) {
    const recommendations = result.recommend_items || [];
    if (recommendations.length && recommendations.some(item => !item.buyDecision || !item.condition)) {
        throw new Error('SERVER_RESTART_REQUIRED');
    }
    if (typeof result.medianPrice !== "undefined") {
        currentMedianPrice = Number(result.medianPrice) || 0;
        document.getElementById('medianPrice').textContent = Math.round(result.medianPrice).toLocaleString();
        document.getElementById('medianPriceBox').style.display = "block";
    } else {
        document.getElementById('medianPriceBox').style.display = "none";
    }
    currentData = recommendations;
    if (window.MarketComparison) {
        window.MarketComparison.configure({ statistics: result.marketStatistics || null });
    }
    updateTable(currentData);
};
