/** @odoo-module **/
/**
 * Multi-UPI rotation for pos_receipt_qr.
 * Everything here is a no-op unless pos.config.show_upi_qr AND pos.config.upi_multi_enabled are ON.
 *
 * - Up to 5 UPI numbers with per-period acceptance limits (server: pos.upi.account)
 * - Each validated order is assigned to a UPI number (stored per order, so reprints show the same QR)
 * - At the switch % (default 90) the cashier is notified and the QR moves to the next number, 1→5→1
 * - Payments are queued locally (offline-safe) and synced to pos.upi.log
 */
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import OrderPaymentValidation from "@point_of_sale/app/utils/order_payment_validation";
import { OrderReceipt } from "@point_of_sale/app/screens/receipt_screen/receipt/order_receipt";
import { grgOrderTotal } from "@pos_receipt_qr/js/receipt_qr";

const LS_PREFIX = "grg_upi_multi_v1_";
const MAX_ORDER_MAP = 500;
const SYNC_INTERVAL_MS = 60000;

const pad = (n) => String(n).padStart(2, "0");
const round2 = (n) => Math.round((Number(n) || 0) * 100) / 100;
const fmt = (n) => "₹" + round2(n).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

class GrgUpiMulti {
    constructor() {
        this.pos = null;
        this.state = null; // server state (accounts, current_account_id, ...)
        this.orderMap = {}; // order uuid -> {account_id, upi_id, merchant_name, name, counted, ts} | {none:true}
        this.queue = []; // payments waiting to be sent to the server
        this.lastShownCurrent = null;
        this._timer = null;
        this._syncing = null;
        this.serverDisabled = false;
    }

    // ---------- basics ----------
    isEnabled(cfg) {
        cfg = cfg || this.pos?.config;
        // serverDisabled: the server says the toggle is OFF (POS tab may still hold cached settings)
        return !!(cfg && cfg.show_upi_qr && cfg.upi_multi_enabled) && !this.serverDisabled;
    }
    get configId() {
        return this.pos?.config?.id;
    }
    _lsKey() {
        return LS_PREFIX + this.configId;
    }
    load() {
        try {
            const raw = localStorage.getItem(this._lsKey());
            if (!raw) return;
            const d = JSON.parse(raw);
            this.state = d.state || null;
            this.orderMap = d.orderMap || {};
            this.queue = d.queue || [];
            this.lastShownCurrent = d.lastShownCurrent ?? null;
            this.serverDisabled = this.state?.enabled === false;
        } catch (e) {
            console.warn("[pos_receipt_qr] UPI multi: cannot read local cache", e);
        }
    }
    save() {
        try {
            const keys = Object.keys(this.orderMap);
            if (keys.length > MAX_ORDER_MAP) {
                keys.sort((a, b) => (this.orderMap[a].ts || 0) - (this.orderMap[b].ts || 0));
                for (const k of keys.slice(0, keys.length - MAX_ORDER_MAP)) delete this.orderMap[k];
            }
            localStorage.setItem(
                this._lsKey(),
                JSON.stringify({
                    state: this.state,
                    orderMap: this.orderMap,
                    queue: this.queue,
                    lastShownCurrent: this.lastShownCurrent,
                })
            );
        } catch (e) {
            console.warn("[pos_receipt_qr] UPI multi: cannot write local cache", e);
        }
    }
    notify(message, type = "warning", sticky = false) {
        try {
            this.pos?.notification?.add(message, {
                title: _t("UPI QR"),
                type,
                sticky,
                autocloseDelay: 10000,
            });
        } catch (e) {
            console.warn("[pos_receipt_qr] notify failed", e);
        }
    }

    // ---------- lifecycle ----------
    async init(pos) {
        this.pos = pos;
        if (!this.isEnabled()) return;
        this.load();
        this._rollPeriodLocally();
        await this.sync();
        clearInterval(this._timer);
        this._timer = setInterval(() => this.sync(), SYNC_INTERVAL_MS);
    }

    /** Send queued payments (may be empty) and refresh state from the server. Offline-safe. */
    async sync() {
        const cfg = this.pos?.config;
        if (!cfg || !(cfg.show_upi_qr && cfg.upi_multi_enabled)) return;
        if (this._syncing) return this._syncing;
        const entries = this.queue.slice();
        this._syncing = (async () => {
            try {
                const st = await this.pos.data.silentCall("pos.config", "grg_upi_register_payments", [
                    [this.configId],
                    entries,
                ]);
                if (st && typeof st === "object") {
                    const sent = new Set(entries.map((e) => e.uuid));
                    this.queue = this.queue.filter((e) => !sent.has(e.uuid));
                    this.applyState(st);
                }
            } catch (e) {
                // offline: keep the queue
            } finally {
                this._syncing = null;
                this.save();
            }
        })();
        return this._syncing;
    }

    /** Take server state, re-apply still-pending local payments, announce QR changes. */
    applyState(st) {
        if (!st || !Array.isArray(st.accounts)) return;
        this.serverDisabled = st.enabled === false;
        for (const e of this.queue) {
            const a = st.accounts.find((x) => x.id === e.account_id);
            if (a) a.used = round2(a.used + e.amount);
        }
        for (const a of st.accounts) this._recalc(a, st);
        this.state = st;
        this._advanceIfNearFull();
        const cur = this.state.current_account_id;
        if (cur && this.lastShownCurrent && cur !== this.lastShownCurrent) {
            const a = this.account(cur);
            if (a) this.notify(_t("UPI QR is now %(name)s (%(upi)s)", { name: a.name, upi: a.upi_id }), "info");
        }
        this.lastShownCurrent = cur || null;
    }

    // ---------- account helpers ----------
    accounts() {
        return this.state?.accounts || [];
    }
    account(id) {
        return this.accounts().find((a) => a.id === id);
    }
    alertPct() {
        return this.state?.alert_percent || 90;
    }
    _recalc(a, st = this.state) {
        a.percent = a.limit ? Math.round((a.used / a.limit) * 1000) / 10 : 0;
    }
    fits(a, amount) {
        return !a.limit || a.used + amount <= a.limit + 0.001;
    }
    nearFull(a) {
        return !!a.limit && a.used >= (a.limit * this.alertPct()) / 100 - 0.001;
    }
    _circular(fromId) {
        const accs = this.accounts();
        const n = accs.length;
        let idx = accs.findIndex((a) => a.id === fromId);
        if (idx < 0) idx = 0;
        const out = [];
        for (let i = 0; i < n; i++) out.push(accs[(idx + i) % n]);
        return out;
    }
    /** If current UPI is at/over the switch %, move to the next one below it (circular). */
    _advanceIfNearFull() {
        if (!this.state) return null;
        const accs = this.accounts();
        if (!accs.length) {
            this.state.current_account_id = false;
            return null;
        }
        let cur = this.account(this.state.current_account_id);
        if (!cur) {
            cur = accs.find((a) => !this.nearFull(a)) || accs[0];
            this.state.current_account_id = cur.id;
        }
        if (this.nearFull(cur)) {
            const next = this._circular(cur.id).slice(1).find((a) => !this.nearFull(a));
            if (next) this.state.current_account_id = next.id;
        }
        return this.account(this.state.current_account_id);
    }
    _localPeriodKey(period) {
        const d = new Date();
        if (period === "daily") return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
        if (period === "monthly") return `${d.getFullYear()}-${pad(d.getMonth() + 1)}`;
        return null;
    }
    /** New day / month while offline: restart local usage until the server confirms. */
    _rollPeriodLocally() {
        if (!this.state) return;
        const local = this._localPeriodKey(this.state.period);
        if (!local) return;
        const serverKey = String(this.state.period_key || "").split("|")[0];
        if (serverKey && serverKey !== local) {
            for (const a of this.accounts()) {
                a.used = 0;
                this._recalc(a);
            }
            for (const e of this.queue) {
                // payments made in the new period still count
                if (String(e.local_key || "") === local) {
                    const a = this.account(e.account_id);
                    if (a) {
                        a.used = round2(a.used + e.amount);
                        this._recalc(a);
                    }
                }
            }
            this.state.period_key = local;
        }
    }

    countableAmount(order, total) {
        const ids = this.state?.count_method_ids || [];
        if (!ids.length) return total;
        let sum = 0;
        for (const p of order.payment_ids || []) {
            if (p.is_change) continue;
            const mid = p.payment_method_id?.id ?? p.payment_method_id;
            if (ids.includes(mid)) sum += Number(p.amount) || 0;
        }
        return sum;
    }

    /** Choose the UPI for an amount: current first, then circular; never exceed a limit. */
    pickAccount(amount) {
        const ring = this._circular(this.state?.current_account_id);
        return (
            ring.find((a) => this.fits(a, amount) && !this.nearFull(a)) ||
            ring.find((a) => this.fits(a, amount)) ||
            null
        );
    }

    // ---------- order flow ----------
    /** Called right before the order is finalized (so auto-print already uses the right QR). */
    assignForOrder(order, total) {
        if (!this.isEnabled() || !order?.uuid) return null;
        if (this.orderMap[order.uuid]) return null;
        if (!(total > 0)) return null; // refunds / zero orders: original behaviour (no QR)
        this._rollPeriodLocally();
        if (!this.state || !this.accounts().length) {
            this.notify(_t("No UPI numbers loaded yet — QR not added to this receipt."), "danger");
            return null;
        }
        const counted = round2(Math.max(0, this.countableAmount(order, total)));
        const prevId = this.state.current_account_id;
        const acc = this.pickAccount(counted);
        if (!acc) {
            this.orderMap[order.uuid] = { none: true, ts: Date.now() };
            this.save();
            this.notify(
                _t("All UPI numbers have reached their limit. UPI QR not printed — please collect %(amt)s by another mode.", {
                    amt: fmt(counted),
                }),
                "danger",
                true
            );
            return null;
        }
        const msgs = [];
        if (prevId && prevId !== acc.id) {
            const prev = this.account(prevId);
            msgs.push(
                _t("%(prev)s cannot accept %(amt)s — using %(name)s (%(upi)s).", {
                    prev: prev?.name || "",
                    amt: fmt(counted),
                    name: acc.name,
                    upi: acc.upi_id,
                })
            );
        }
        this.state.current_account_id = acc.id;

        const entry = {
            account_id: acc.id,
            upi_id: acc.upi_id,
            merchant_name: acc.merchant_name || this.state.merchant_name || "",
            name: acc.name,
            counted,
            ts: Date.now(),
        };
        this.orderMap[order.uuid] = entry;

        if (counted > 0) {
            const wasNear = this.nearFull(acc);
            acc.used = round2(acc.used + counted);
            this._recalc(acc);
            this.queue.push({
                uuid: order.uuid,
                order_ref: order.pos_reference || order.name || "",
                amount: counted,
                account_id: acc.id,
                upi_id: acc.upi_id,
                date: new Date().toISOString().slice(0, 19).replace("T", " "),
                local_key: this._localPeriodKey(this.state.period),
            });
            if (!wasNear && this.nearFull(acc)) {
                msgs.push(
                    _t("⚠ %(name)s (%(upi)s) reached %(pct)s% of its limit (%(used)s / %(limit)s).", {
                        name: acc.name,
                        upi: acc.upi_id,
                        pct: acc.percent,
                        used: fmt(acc.used),
                        limit: fmt(acc.limit),
                    })
                );
                const next = this._advanceIfNearFull();
                if (next && next.id !== acc.id) {
                    msgs.push(_t("Next QR switched to %(name)s (%(upi)s).", { name: next.name, upi: next.upi_id }));
                } else {
                    msgs.push(_t("All UPI numbers are near their limit — please update limits or collect by another mode."));
                }
            }
        }
        this.lastShownCurrent = this.state.current_account_id;
        this.save();
        if (msgs.length) this.notify(msgs.join(" "), "warning", false);
        return entry;
    }

    /** After finalizeValidation: roll back if validation failed, otherwise sync. */
    afterValidation(order, entry) {
        if (!entry) return;
        if (order.state === "draft") {
            // validation failed (server error) → undo
            delete this.orderMap[order.uuid];
            const q = this.queue.find((e) => e.uuid === order.uuid);
            if (q) {
                this.queue = this.queue.filter((e) => e.uuid !== order.uuid);
                const a = this.account(q.account_id);
                if (a) {
                    a.used = round2(Math.max(0, a.used - q.amount));
                    this._recalc(a);
                }
            }
            this.save();
            return;
        }
        const q = this.queue.find((e) => e.uuid === order.uuid);
        if (q) q.order_ref = order.pos_reference || order.name || q.order_ref;
        this.save();
        this.sync();
    }

    /** QR to show on a receipt. Reprints use the stored assignment; unknown orders use the current UPI. */
    forOrder(order) {
        const sel = order?.uuid && this.orderMap[order.uuid];
        if (sel) return sel;
        const cur = this.account(this.state?.current_account_id);
        if (!cur) return null;
        return {
            account_id: cur.id,
            upi_id: cur.upi_id,
            merchant_name: cur.merchant_name || this.state.merchant_name || "",
            name: cur.name,
        };
    }
}

export const grgUpiMulti = new GrgUpiMulti();

// ---- start-up: load state once POS data is ready ----
patch(PosStore.prototype, {
    async afterProcessServerData(...args) {
        const res = await super.afterProcessServerData(...args);
        try {
            if (grgUpiMulti.isEnabled(this.config)) {
                grgUpiMulti.init(this); // not awaited: never block POS start
            }
        } catch (e) {
            console.error("[pos_receipt_qr] UPI multi init error:", e);
        }
        return res;
    },
});

// ---- order validation hook (Payment screen, fast payment, Quick UPI Pay all go through here) ----
patch(OrderPaymentValidation.prototype, {
    async finalizeValidation(...args) {
        let entry = null;
        const order = this.order;
        try {
            if (grgUpiMulti.isEnabled(this.pos?.config)) {
                if (!grgUpiMulti.pos) grgUpiMulti.pos = this.pos;
                entry = grgUpiMulti.assignForOrder(order, grgOrderTotal(order));
            }
        } catch (e) {
            console.error("[pos_receipt_qr] UPI multi assign error:", e);
        }
        const res = await super.finalizeValidation(...args);
        try {
            if (entry) grgUpiMulti.afterValidation(order, entry);
        } catch (e) {
            console.error("[pos_receipt_qr] UPI multi after-validation error:", e);
        }
        return res;
    },
});

// ---- receipt: QR of the assigned UPI ----
patch(OrderReceipt.prototype, {
    grgUpiMultiData(order) {
        try {
            const cfg = order?.config;
            if (!grgUpiMulti.isEnabled(cfg)) return null; // → original single-UPI behaviour
            const total = grgOrderTotal(order);
            if (!(total > 0)) return { show: false };
            const sel = grgUpiMulti.forOrder(order);
            if (!sel || sel.none || !sel.upi_id) return { show: false };
            const amount = total.toFixed(2);
            const src = this.getUpiQrUrl(order, amount, {
                upi_id: sel.upi_id,
                upi_merchant_name: sel.merchant_name || cfg?.upi_merchant_name || "Merchant",
            });
            return { show: true, amount, upiId: sel.upi_id, src };
        } catch (e) {
            console.error("[pos_receipt_qr] grgUpiMultiData error:", e);
            return { show: false };
        }
    },
});
