from odoo import _, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_compare, float_round, format_date, formatLang


class PosConfig(models.Model):
    _inherit = 'pos.config'

    enable_consign_redemption = fields.Boolean(
        string='Enable Consignment Redemption', default=False,
        help='Allow online, server-authorized consignment redemption in this POS.',
    )

    def _get_consign_redemption_product_id(self):
        """Return the consign redemption service product ID."""
        product = self.env.ref(
            'woow_loyalty_consign.consign_redemption_product',
            raise_if_not_found=False,
        )
        return product.id if product else False

    def use_consign_card_code(self, code, partner_id, order_id=False):
        """Validate a consignment card by barcode code and return card data.

        ``order_id`` is the server id of the order being edited, if it has one.
        """
        self.ensure_one()
        if not self.enable_consign_redemption:
            return {
                'successful': False,
                'payload': {'error_message': _('Consignment redemption is disabled for this POS.')},
            }
        card = self.env['loyalty.card'].search([
            ('code', '=', code),
            ('is_consign', '=', True),
            ('active', '=', True),
            ('company_id', '=', self.company_id.id),
            ('program_id.active', '=', True),
        ], limit=1)

        if not card:
            return {
                'successful': False,
                'payload': {'error_message': _('Consignment card not found.'), 'not_found': True},
            }

        # An exact barcode may auto-select its owner.  If the cashier already
        # selected a customer, ownership must still match exactly.
        if partner_id and card.partner_id and card.partner_id.id != partner_id:
            return {
                'successful': False,
                'payload': {'error_message': _('This card does not belong to the selected customer.')},
            }

        return {
            'successful': True,
            'payload': self._prepare_consign_card_payload(
                card, self._get_consign_qty_held_by_order(order_id),
            ),
        }

    def get_partner_consign_cards(self, partner_id, order_id=False):
        """Get all active consignment cards for a specific partner.

        ``order_id`` is the server id of the order being edited, if it has one.
        """
        self.ensure_one()
        if not self.enable_consign_redemption:
            return {
                'successful': False,
                'payload': {'error_message': _('Consignment redemption is disabled for this POS.')},
            }
        if not partner_id:
            return {'successful': False, 'payload': {'error_message': _('No customer selected.')}}

        cards = self.env['loyalty.card'].search([
            ('is_consign', '=', True),
            ('active', '=', True),
            ('partner_id', '=', partner_id),
            ('company_id', '=', self.company_id.id),
            ('program_id.active', '=', True),
        ])

        held = self._get_consign_qty_held_by_order(order_id)
        qty_digits = self.env['decimal.precision'].precision_get('Product Unit of Measure')
        result = []
        for card in cards:
            payload = self._prepare_consign_card_payload(card, held)
            if not payload['lines']:
                continue
            payload['active_items'] = len(payload['lines'])
            # Without rounding the cashier sees sums such as 3.3000000000000003.
            payload['total_available_qty'] = float_round(
                sum(line['qty_available'] for line in payload['lines']),
                precision_digits=qty_digits,
            )
            result.append(payload)

        return {'successful': True, 'payload': {'cards': result}}

    def check_consign_refund(self, refunds, partner_id):
        """Tell the cashier, before payment, what goes back to the consignment card.

        ``refunds`` is a list of [redemption order line id, quantity]. Nothing
        is written: the quantities go back when the refund order is paid.
        """
        self.ensure_one()
        lines = self.env['pos.order.line'].browse([line_id for line_id, _qty in refunds])
        lines.check_access('read')
        requests = [
            (line, quantity, line)
            for line, (_line_id, quantity) in zip(lines, refunds)
            if line.consign_card_id and quantity > 0
        ]
        try:
            self.env['pos.order']._plan_consign_return(
                requests, self.env['res.partner'].browse(partner_id or []), self.company_id,
            )
        except ValidationError as error:
            return {'successful': False, 'payload': {'error_message': error.args[0]}}
        cards = lines.sudo().consign_card_id
        message = _(
            'After payment, this goes back to the consignment card of %(customer)s: %(items)s',
            customer=', '.join(cards.partner_id.mapped('name')),
            items=', '.join(
                '%s × %s' % (
                    line.product_id.display_name,
                    formatLang(self.env, quantity, dp='Product Unit of Measure'),
                )
                for line, quantity, _line in requests
            ),
        )
        # The expiration date does not stop a redemption, so the items do go back.
        expired = cards.filtered(
            lambda card: card.expiration_date and card.expiration_date < fields.Date.context_today(card)
        )
        if expired:
            message += '\n' + _(
                'This card expired on %s.', format_date(self.env, min(expired.mapped('expiration_date'))),
            )
        return {'successful': True, 'payload': {'message': message, 'expired': bool(expired)}}

    def _get_consign_qty_held_by_order(self, order_id):
        """Return {consign line id: quantity} reserved by this draft order itself.

        Going to payment reserves the redeemed items. That reservation is
        replaced when the order is sent again, so its own quantity is still
        available to the order; the POS subtracts the current order lines.
        """
        order = self.env['pos.order'].browse(order_id or []).exists()
        # Cashiers have no read access to holds, see _capture_consign_redemption.
        hold = order.consign_hold_id.sudo()
        held = {}
        if order.state == 'draft' and hold.state == 'active':
            for allocation in hold.allocation_line_ids:
                line_id = allocation.aggregate_line_id.id
                held[line_id] = held.get(line_id, 0.0) + allocation.quantity
        return held

    def _prepare_consign_card_payload(self, card, held=None):
        """Build the standard card payload dict sent to the POS frontend.

        ``held`` comes from ``_get_consign_qty_held_by_order``.
        """
        held = held or {}
        lines = []
        for line in card.consign_line_ids.filtered(lambda item: item.state == 'active'):
            rounding = line.product_uom_id.rounding
            available = line.qty_available + held.get(line.id, 0.0)
            # The ledger sums floats: a used-up item can be left with 1.1e-16.
            if float_compare(available, 0.0, precision_rounding=rounding) <= 0:
                continue
            lines.append({
                'id': line.id,
                'product_id': line.product_id.id,
                'product_name': line.product_desc or line.product_id.display_name,
                # Drop float noise such as 10.870000000000001 left by the ledger sum.
                'qty_available': float_round(available, precision_rounding=rounding),
                'uom_rounding': rounding,
                'unit_price': line.unit_price,
            })
        return {
            'card_id': card.id,
            'card_code': card.code,
            'partner_id': card.partner_id.id,
            'partner_name': card.partner_id.name,
            'program_name': card.program_id.name,
            'consign_redemption_product_id': self._get_consign_redemption_product_id(),
            'lines': lines,
        }
