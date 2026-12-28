/** @odoo-module **/

import { roundDecimals, roundPrecision } from "@web/core/utils/numbers";

/** Quantity of one card item that the lines of this order already redeem. */
function qtyInOrder(order, cardId, productId) {
    return order.lines
        .filter((line) => line.consign_card_id?.id === cardId && line.product_id.id === productId)
        .reduce((sum, line) => sum + Math.max(line.qty, 0), 0);
}

/**
 * What can still be added to this order from a card sent by the server.
 *
 * The server includes the quantities it holds for this order, so subtracting
 * the current lines is right both before and after going to payment. Items
 * with nothing left are dropped.
 */
export function remainingForOrder(card, order, qtyDigits) {
    const lines = card.lines
        .map((line) => ({
            ...line,
            qty_available: Math.max(
                0,
                roundPrecision(
                    line.qty_available - qtyInOrder(order, card.card_id, line.product_id),
                    line.uom_rounding
                )
            ),
        }))
        .filter((line) => line.qty_available > 0);
    return {
        ...card,
        lines,
        active_items: lines.length,
        total_available_qty: roundDecimals(
            lines.reduce((sum, line) => sum + line.qty_available, 0),
            qtyDigits
        ),
    };
}
