/** @odoo-module **/

import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import { patch } from "@web/core/utils/patch";

// Consignment authorization and capture are performed atomically by the
// server-side pos.order._process_order() adapter.  No post-payment RPC is
// allowed here: a second frontend confirmation path could leave a paid order
// uncovered when it fails after the native POS sync already succeeded.

patch(PaymentScreen.prototype, {
    /** See getSyncAllOrdersContext: this order can still go back to the payment screen. */
    async _finalizeValidation() {
        this.pos.consignValidatingUuid = this.props.orderUuid;
        try {
            return await super._finalizeValidation(...arguments);
        } finally {
            this.pos.consignValidatingUuid = null;
        }
    },
});
