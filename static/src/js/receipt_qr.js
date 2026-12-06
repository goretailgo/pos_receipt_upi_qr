/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { loadJS } from "@web/core/assets";
import { OrderReceipt } from "@point_of_sale/app/screens/receipt_screen/receipt/order_receipt";

const QR_LIB_URL = "/pos_receipt_qr/static/src/js/qrcode.js";
const _qrCache = new Map();
let _libPromise = null;

function hasQrLib() {
    return typeof window.qrcode === "function";
}

function ensureQrLib() {
    if (hasQrLib()) return Promise.resolve(true);
    if (!_libPromise) {
        _libPromise = loadJS(QR_LIB_URL)
            .then(() => hasQrLib())
            .catch((e) => {
                console.warn("[pos_receipt_qr] QR lib load failed:", e);
                _libPromise = null;
                return false;
            });
    }
    return _libPromise;
}
// Preload at POS start (server online) -> works offline later
ensureQrLib();

function makeQrDataUrl(text) {
    const q = window.qrcode(0, "M");
    q.addData(text);
    q.make();
    const cells = q.getModuleCount() + 8;
    const cellSize = Math.max(2, Math.floor(360 / cells));
    return q.createDataURL(cellSize, cellSize * 4);
}

function _num(v) {
    if (typeof v === "function") return NaN;
    const n = Number(v);
    return Number.isFinite(n) ? n : NaN;
}

export function grgOrderTotal(order) {
    if (!order) return 0;
    const candidates = [];
    try { candidates.push(order.priceIncl); } catch (e) {}
    try { if (typeof order.getTotalWithTax === "function") candidates.push(order.getTotalWithTax()); } catch (e) {}
    try { candidates.push(order.amount_total); } catch (e) {}
    for (const c of candidates) {
        const n = _num(c);
        if (Number.isFinite(n) && n !== 0) return n;
    }
    try {
        let sum = 0;
        for (const l of order.lines || []) {
            const v = _num(l.priceIncl ?? l.price_subtotal_incl);
            if (Number.isFinite(v)) sum += v;
        }
        return sum;
    } catch (e) {
        return 0;
    }
}

function _upiString(cfg, amount) {
    const pa = String(cfg.upi_id).trim();
    const pn = encodeURIComponent(cfg.upi_merchant_name || "Merchant");
    return `upi://pay?pa=${pa}&pn=${pn}&am=${amount}&cu=INR&tn=POS%20Payment`;
}

patch(OrderReceipt.prototype, {
    getUpiQrUrl(order, amount, upiAccount) {
        try {
            // upiAccount ({upi_id, upi_merchant_name}) is only passed by the Multi-UPI feature
            const cfg = upiAccount || order?.config;
            if (!cfg?.upi_id) return "";
            amount = amount || grgOrderTotal(order).toFixed(2);
            const upi = _upiString(cfg, amount);
            if (_qrCache.has(upi)) return _qrCache.get(upi);
            if (hasQrLib()) {
                const src = makeQrDataUrl(upi);
                if (_qrCache.size > 50) _qrCache.clear();
                _qrCache.set(upi, src);
                return src;
            }
            // Library not ready yet: trigger load, use server QR for now (not cached)
            ensureQrLib();
            return `/pos/upi_qr?upi_id=${encodeURIComponent(cfg.upi_id)}&amount=${amount}&merchant_name=${encodeURIComponent(cfg.upi_merchant_name || "Merchant")}`;
        } catch (e) {
            console.error("[pos_receipt_qr] getUpiQrUrl error:", e);
            return "";
        }
    },

    grgUpiData(order) {
        try {
            const cfg = order?.config;
            // Multi-UPI rotation (only when its toggle is ON); otherwise original behaviour below
            if (cfg?.show_upi_qr && cfg?.upi_multi_enabled && typeof this.grgUpiMultiData === "function") {
                const multi = this.grgUpiMultiData(order);
                if (multi) return multi; // null = rotation not active right now
            }
            if (!cfg?.show_upi_qr || !cfg?.upi_id) return { show: false };
            const total = grgOrderTotal(order);
            if (!(total > 0)) return { show: false };
            const amount = total.toFixed(2);
            return { show: true, amount, upiId: cfg.upi_id, src: this.getUpiQrUrl(order, amount) };
        } catch (e) {
            console.error("[pos_receipt_qr] grgUpiData error:", e);
            return { show: false };
        }
    },
});
