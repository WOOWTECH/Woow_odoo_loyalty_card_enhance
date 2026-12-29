/** @odoo-module **/

import { PosStore } from "@point_of_sale/app/store/pos_store";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { consignRefundLines } from "@woow_loyalty_consign_pos/overrides/utils/consign_refund";

patch(PosStore.prototype, {
    async pay() {
        const order = this.get_order();
        const hasConsignIntent = order?.lines.some(
            (line) => line.consign_card_id && line.consign_covered_qty > 0
        );
        if (hasConsignIntent) {
            if (!navigator.onLine) {
                this.notification.add(
                    _t("Consignment redemption requires an online authorization before payment."),
                    { type: "danger" }
                );
                return;
            }
            try {
                // Persist the draft intent first. The backend authorizes from
                // those exact lines; only a successful sync may open payment.
                await this.syncAllOrders({ orders: [order], throw: true });
            } catch (error) {
                console.error("[ConsignRedemption] Online authorization failed:", error);
                this.notification.add(
                    _t("Consignment authorization failed. The order remains unpaid; refresh the card balance and retry."),
                    { type: "danger" }
                );
                return;
            }
        }
        const refundLines = order ? consignRefundLines(order) : [];
        if (refundLines.length && !(await this._announceConsignRefund(order, refundLines))) {
            return;
        }
        return super.pay(...arguments);
    },

    /**
     * A paid order that is sent later, after the connection was lost, is already
     * settled with the customer. The server must save it: refusing it would also
     * keep back every later order of this register.
     */
    getSyncAllOrdersContext(orders) {
        return {
            ...super.getSyncAllOrdersContext(...arguments),
            consign_refund_paid_uuids: orders
                .filter((order) => order.finalized && order.uuid !== this.consignValidatingUuid)
                .map((order) => order.uuid),
        };
    },

    /** Ask the server before money moves: it knows the card and what is left to give back. */
    async _announceConsignRefund(order, refundLines) {
        let result;
        try {
            result = await this.data.call("pos.config", "check_consign_refund", [
                [this.config.id],
                refundLines.map((line) => [line.refunded_orderline_id.id, -line.qty]),
                order.get_partner()?.id || false,
            ]);
        } catch (error) {
            console.error("[ConsignRedemption] Refund check failed:", error);
            this.notification.add(
                _t("Consigned items can only be refunded online. Check the connection and retry."),
                { type: "danger" }
            );
            return false;
        }
        const { error_message, message, expired } = result.payload;
        this.notification.add(result.successful ? message : error_message, {
            type: !result.successful ? "danger" : expired ? "warning" : "info",
        });
        return result.successful;
    },
});
