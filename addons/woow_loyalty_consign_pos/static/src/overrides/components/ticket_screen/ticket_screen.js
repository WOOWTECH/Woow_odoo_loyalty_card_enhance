/** @odoo-module **/

import { TicketScreen } from "@point_of_sale/app/screens/ticket_screen/ticket_screen";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { consignRefundLines } from "@woow_loyalty_consign_pos/overrides/utils/consign_refund";

patch(TicketScreen.prototype, {
    /** The note is on the order screen for the cashier and on the receipt for the customer. */
    postRefund(destinationOrder) {
        super.postRefund(...arguments);
        for (const line of consignRefundLines(destinationOrder)) {
            line.set_customer_note(_t("Goes back to the consignment card"));
        }
    },
});
