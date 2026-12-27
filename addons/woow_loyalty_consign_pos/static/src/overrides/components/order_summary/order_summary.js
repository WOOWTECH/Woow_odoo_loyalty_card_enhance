/** @odoo-module **/

import { OrderSummary } from "@point_of_sale/app/screens/product_screen/order_summary/order_summary";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";

patch(OrderSummary.prototype, {
    /**
     * The server refuses the payment when a redemption line no longer has the
     * quantity and zero price chosen in the consignment dialog, which is also
     * where the available quantity is checked. The numpad can only remove it.
     */
    async updateSelectedOrderline({ key }) {
        const order = this.currentOrder;
        const line = order?.get_selected_orderline();
        if (!line && key === "-") {
            // Nothing to negate: Odoo itself fails here without a selected line,
            // as after removing a consignment line below.
            this.numberBuffer.reset();
            return;
        }
        if (!line?.consign_card_id) {
            return super.updateSelectedOrderline(...arguments);
        }
        this.numberBuffer.reset();
        if (key === "Backspace" || key === "Delete") {
            // Not via quantity 0, which the server refuses as well.
            order.removeOrderline(line);
            // Elsewhere removing takes two presses: the second must not hit
            // the next line.
            order.uiState.selected_orderline_uuid = null;
            this.pos.numpadMode = "quantity";
            this.pos.updateRewards();
            return;
        }
        this.notification.add(
            _t("A consignment line cannot be changed with the numpad. Remove it with ⌫ and add it again with the Consignment button."),
            { type: "warning" }
        );
    },
});
