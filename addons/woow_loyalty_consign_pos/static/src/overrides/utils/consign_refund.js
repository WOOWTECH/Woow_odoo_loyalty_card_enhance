/** @odoo-module **/

/** Lines of a refund order that give redeemed items back to a consignment card. */
export function consignRefundLines(order) {
    return order.lines.filter(
        (line) => line.qty < 0 && line.refunded_orderline_id?.is_consign_redemption
    );
}
