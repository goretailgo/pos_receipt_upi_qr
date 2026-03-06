/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { OrderReceipt } from "@point_of_sale/app/screens/receipt_screen/receipt/order_receipt";

patch(OrderReceipt.prototype, {
    getUpiQrUrl(order) {
        try {
            const cfg = order?.config;
            if (!cfg?.upi_id) return '';
            const amount = (order.amount_total || 0).toFixed(2);
            const name = encodeURIComponent(cfg.upi_merchant_name || 'Merchant');
            const upiId = encodeURIComponent(cfg.upi_id);
            const url = `/pos/upi_qr?upi_id=${upiId}&amount=${amount}&merchant_name=${name}`;
            console.log('UPI QR URL:', url);
            return url;
        } catch(e) {
            console.error('getUpiQrUrl error:', e);
            return '';
        }
    },
});
