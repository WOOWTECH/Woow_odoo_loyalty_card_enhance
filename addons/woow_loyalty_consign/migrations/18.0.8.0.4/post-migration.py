"""Close used-up consignment lines that a float residue kept active.

The ledger sums floats: 0.8 - (0.1 + 0.7) leaves 1.1e-16. The projection now
treats less than half the unit rounding as used up; lines last reconciled before
that keep their old state until the next movement, so correct them here with the
same rule. Only the state (with its is_cancelled mirror) and the active item
count of the cards change. Quantities, amounts and movements stay as they are.
Running it again finds nothing to correct.
"""

import logging


_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE loyalty_consign_line line
           SET state = CASE WHEN COALESCE(line.qty_revoked, 0) > 0
                            THEN 'cancelled' ELSE 'depleted' END,
               is_cancelled = COALESCE(line.qty_revoked, 0) > 0
          FROM uom_uom uom
         WHERE uom.id = line.product_uom_id
           AND line.state = 'active'
           AND line.qty_remaining < uom.rounding / 2
     RETURNING line.card_id
        """
    )
    card_ids = sorted({row[0] for row in cr.fetchall()})
    if not card_ids:
        return
    cr.execute(
        """
        UPDATE loyalty_card card
           SET consign_active_lines = (
                   SELECT COUNT(*)
                     FROM loyalty_consign_line line
                    WHERE line.card_id = card.id
                      AND line.state = 'active'
                      AND line.qty_available > 0
               )
         WHERE card.id = ANY(%s)
        """,
        (card_ids,),
    )
    _logger.info(
        'Used-up consignment lines on %s card(s) are no longer active', len(card_ids),
    )
