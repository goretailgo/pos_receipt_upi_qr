/** @odoo-module **/
import { Component, useState, onWillStart } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { Dialog } from "@web/core/dialog/dialog";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { Navbar } from "@point_of_sale/app/components/navbar/navbar";
import { grgUpiMulti } from "@pos_receipt_qr/js/upi_multi";

const TYPE_STYLE = {
    payment: { badge: "text-bg-success", color: "#198754" },
    alert: { badge: "text-bg-warning", color: "#ffc107" },
    switch: { badge: "text-bg-info", color: "#0dcaf0" },
    blocked: { badge: "text-bg-danger", color: "#dc3545" },
    reset: { badge: "text-bg-secondary", color: "#6c757d" },
};

export class GrgUpiLogsDialog extends Component {
    static template = "pos_receipt_qr.UpiLogsDialog";
    static components = { Dialog };
    static props = { close: Function };

    setup() {
        this.pos = usePos();
        this.periods = [
            { key: "today", label: _t("Today") },
            { key: "period", label: _t("Current Limit Period") },
            { key: "month", label: _t("This Month") },
            { key: "all", label: _t("All") },
        ];
        this.state = useState({ period: "today", accountId: "", loading: true, error: "", data: null });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.loading = true;
        this.state.error = "";
        try {
            await grgUpiMulti.sync(); // push any pending payments first
            const res = await this.pos.data.call("pos.config", "grg_upi_get_logs", [
                [this.pos.config.id],
                this.state.period,
                this.state.accountId ? parseInt(this.state.accountId) : false,
                300,
            ]);
            this.state.data = res;
            if (res?.state) grgUpiMulti.applyState(res.state);
        } catch (e) {
            this.state.error = _t("Could not load logs from server (offline?). Showing local status only.");
        }
        this.state.loading = false;
    }

    setPeriod(key) {
        this.state.period = key;
        this.load();
    }
    onAccountChange(ev) {
        this.state.accountId = ev.target.value;
        this.load();
    }

    get accounts() {
        return grgUpiMulti.state?.accounts || this.state.data?.state?.accounts || [];
    }
    get currentId() {
        return grgUpiMulti.state?.current_account_id || this.state.data?.state?.current_account_id;
    }
    get alertPct() {
        return grgUpiMulti.alertPct();
    }
    get logs() {
        return this.state.data?.logs || [];
    }
    get pendingCount() {
        return grgUpiMulti.queue.length;
    }
    get totalAmount() {
        return this.state.data?.total_amount || 0;
    }
    get totalCount() {
        return this.state.data?.total_count || 0;
    }
    summaryFor(accountId) {
        return (this.state.data?.summary || []).find((s) => s.account_id === accountId);
    }
    isSelected(acc) {
        return String(acc.id) === String(this.state.accountId);
    }
    fmt(n) {
        return "₹" + (Number(n) || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }
    barClass(a) {
        if (a.percent >= 100) return "bg-danger";
        if (a.percent >= this.alertPct) return "bg-warning";
        return "bg-success";
    }
    barStyle(a) {
        return `width: ${Math.min(100, a.percent || 0)}%`;
    }
    typeBadge(t) {
        return (TYPE_STYLE[t] || TYPE_STYLE.reset).badge;
    }
    rowStyle(t) {
        return `border-left: 4px solid ${(TYPE_STYLE[t] || TYPE_STYLE.reset).color};`;
    }
}

patch(Navbar.prototype, {
    get showGrgUpiLogs() {
        return grgUpiMulti.isEnabled(this.pos?.config);
    },
    openGrgUpiLogs() {
        this.dialog.add(GrgUpiLogsDialog, {});
    },
});
