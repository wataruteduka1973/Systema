/**
 * Helpers shared by the page scripts. Loaded by base.html before any page script.
 *
 *   Systema.yen(1200)                      // '1,200円'; a missing value gives '—' or the 2nd argument
 *   Systema.dateTime(value, '未取得')       // full date and time
 *   Systema.shortDateTime(value)           // month, day and time
 *   Systema.element('p', 'mb-0', text)     // text is set with textContent, never as HTML
 *   await Systema.requestJson(url, {method: 'PATCH', body, fallback: '更新できませんでした'})
 *
 * window.systemaCsrfHeaders(headers) adds the CSRF token for scripts that call fetch() themselves.
 */
(function () {
    'use strict';

    function getCookie(name) {
        const prefix = `${name}=`;
        return document.cookie
            .split(';')
            .map(value => value.trim())
            .find(value => value.startsWith(prefix))
            ?.slice(prefix.length) || '';
    }

    function csrfHeaders(headers = {}) {
        return { ...headers, 'X-CSRFToken': decodeURIComponent(getCookie('csrftoken')) };
    }

    function yen(value, empty = '—') {
        if (value === null || value === undefined || value === '') return empty;
        const number = Number(value);
        return Number.isFinite(number) ? `${number.toLocaleString('ja-JP')}円` : empty;
    }

    function formatDate(value, empty, options) {
        if (!value) return empty;
        const date = new Date(value);
        return Number.isNaN(date.getTime()) ? empty : date.toLocaleString('ja-JP', options);
    }

    const dateTime = (value, empty = '-') => formatDate(value, empty);
    const shortDateTime = (value, empty = '-') => formatDate(value, empty,
        { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });

    function element(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined && text !== null) node.textContent = text;
        return node;
    }

    /**
     * Same-origin JSON request. Resolves with the response body ({} for 204) and throws an Error
     * carrying the server's message otherwise, including when the body is not JSON (for example a
     * login page returned after the session expired).
     */
    async function requestJson(url, { fallback, headers, ...options } = {}) {
        const response = await fetch(url, {
            ...options,
            headers: csrfHeaders({ 'Content-Type': 'application/json', ...headers }),
        });
        if (response.status === 204) return {};
        let body;
        try {
            body = await response.json();
        } catch (_) {
            throw new Error(fallback || `通信に失敗しました（HTTP ${response.status}）。ログイン状態を確認してください。`);
        }
        if (!response.ok) {
            throw new Error(body.error?.message || body.error || fallback || `通信エラー (${response.status})`);
        }
        return body;
    }

    window.systemaCsrfHeaders = csrfHeaders;
    window.Systema = { yen, dateTime, shortDateTime, element, requestJson };
})();
