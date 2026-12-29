import hashlib
import json

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare, float_round, formatLang


# The POS client receives these with every other order field and sends its copy
# back on the next sync. It must never overwrite what the server recorded.
_SERVER_ONLY_FIELDS = (
    'consign_hold_id', 'consign_authorize_operation_id',
    'consign_capture_operation_id', 'consign_allocation_hash', 'consign_state',
)


class PosOrder(models.Model):
    _inherit = 'pos.order'

    consign_hold_id = fields.Many2one(
        'loyalty.consign.hold', readonly=True, copy=False, ondelete='restrict',
    )
    consign_authorize_operation_id = fields.Many2one(
        'loyalty.consign.operation', readonly=True, copy=False, ondelete='restrict',
    )
    consign_capture_operation_id = fields.Many2one(
        'loyalty.consign.operation', readonly=True, copy=False, ondelete='restrict',
    )
    consign_allocation_hash = fields.Char(readonly=True, copy=False, index=True)
    consign_state = fields.Selection(
        [('none', 'None'), ('authorized', 'Authorized'), ('captured', 'Captured'),
         ('released', 'Released'), ('exception', 'Payment Exception')],
        default='none', readonly=True, copy=False,
    )

    def _consign_requests_from_persisted_lines(self):
        """Derive engine input exclusively from persisted POS order lines."""
        self.ensure_one()
        requests = []
        for line in self.lines.filtered('consign_card_id'):
            if line.refunded_orderline_id and line.qty < 0:
                # A refund made in the backend by an earlier version copied the
                # card. It gives back, see _return_consign_redemption.
                continue
            rounding = line.product_uom_id.rounding
            if (
                not line.is_consign_redemption
                or float_compare(line.qty, 0, precision_rounding=rounding) <= 0
                or float_compare(
                    line.consign_covered_qty,
                    line.qty,
                    precision_rounding=rounding,
                ) != 0
                or not self.currency_id.is_zero(line.price_unit)
            ):
                raise ValidationError(_(
                    'A POS consignment line must preserve its zero-priced '
                    'persisted quantity and declared coverage.'
                ))
            requests.append({
                'card_id': line.consign_card_id.id,
                'product_id': line.product_id.id,
                'product_uom_id': line.product_uom_id.id,
                # Persisted line quantity is authority; the declared coverage
                # is only an equality-checked intent snapshot.
                'quantity': line.qty,
            })
        return requests

    @staticmethod
    def _consign_request_hash(requests):
        canonical = sorted(
            requests,
            key=lambda item: (
                item['card_id'], item['product_id'], item['product_uom_id'],
                item['quantity'],
            ),
        )
        encoded = json.dumps(canonical, sort_keys=True, separators=(',', ':')).encode()
        return hashlib.sha256(encoded).hexdigest()

    def _authorize_consign_redemption(self):
        """Private POS backend seam; never trust frontend line identifiers."""
        self.ensure_one()
        if not self.config_id.enable_consign_redemption:
            raise ValidationError(_('Consignment redemption is disabled for this POS.'))
        if not self.partner_id:
            raise ValidationError(_('A customer is required for consignment redemption.'))
        requests = self._consign_requests_from_persisted_lines()
        if not requests:
            return False
        allocation_hash = self._consign_request_hash(requests)
        previous_hold = self.consign_hold_id.sudo()
        if self.state == 'draft':
            # An overdue Hold can be neither captured nor released: expire it so
            # that going to payment again reserves the items afresh.
            previous_hold._expire_due_holds()
        if (
            self.consign_state == 'authorized'
            and self.consign_allocation_hash == allocation_hash
            and (previous_hold.state == 'active' or self.state != 'draft')
        ):
            return self.consign_authorize_operation_id
        self._release_consign_hold()
        idempotency_key = 'pos-authorize-%s-%s' % (self.id, allocation_hash)
        if previous_hold:
            # Same quantities again after another Hold: without this the engine
            # would replay the first authorization and return its released Hold.
            idempotency_key += '-after-%s' % previous_hold.id
        operation = self.env['loyalty.consign.engine']._authorize(
            self, self.partner_id, requests, idempotency_key,
        )
        hold = operation.hold_ids
        if len(hold) != 1:
            raise ValidationError(_('The POS consignment authorization is invalid.'))
        self.sudo().write({
            'consign_hold_id': hold.id,
            'consign_authorize_operation_id': operation.id,
            'consign_allocation_hash': allocation_hash,
            'consign_state': 'authorized',
        })
        return operation

    def _capture_consign_redemption(self):
        """Capture a current POS Hold; errors abort POS sync rather than being hidden."""
        self.ensure_one()
        if self.consign_state == 'captured':
            return self.consign_capture_operation_id
        if self.consign_state != 'authorized' or not self.consign_hold_id:
            return False
        # POS cashiers can sell and redeem but do not have general ledger-Hold
        # read access. Only inspect this Hold linked to the persisted order;
        # the engine still validates its exact source, customer and company.
        hold = self.consign_hold_id.sudo()
        if hold.state != 'active' or hold.expires_at <= fields.Datetime.now():
            self.sudo().write({'consign_state': 'exception'})
            raise ValidationError(_(
                'The POS consignment Hold expired before payment finalization. '
                'Do not complete this payment; re-authorize it online.'
            ))
        operation = self.env['loyalty.consign.engine']._capture(
            self, self.partner_id, hold,
            'pos-capture-%s-%s' % (self.id, self.consign_allocation_hash),
        )
        self.sudo().write({
            'consign_capture_operation_id': operation.id,
            'consign_state': 'captured',
        })
        return operation

    def _release_consign_hold(self):
        """Release the linked Hold if it is still active; an overdue one expires."""
        self.ensure_one()
        hold = self.consign_hold_id.sudo()
        hold._expire_due_holds()
        if hold.state != 'active':
            return False
        return self.env['loyalty.consign.engine']._release(
            self, self.partner_id, hold, 'pos-release-%s-hold-%s' % (self.id, hold.id),
        )

    def _release_consign_redemption(self):
        self.ensure_one()
        if self.consign_state != 'authorized' or not self.consign_hold_id:
            return False
        operation = self._release_consign_hold()
        if operation:
            self.sudo().write({'consign_state': 'released'})
        return operation

    def _consign_refund_requests(self):
        """Return (redemption line, quantity, refund line) for each refund line."""
        self.ensure_one()
        return [
            (line.refunded_orderline_id, -line.qty, line)
            for line in self.lines
            if line.qty < 0 and line.refunded_orderline_id.consign_card_id
        ]

    @api.model
    def _plan_consign_return(
        self, requests, partner, company, refund_order=None, allow_archived=False, asked=None,
    ):
        """Split refunded redemptions over the ledger movements that took them.

        ``requests`` comes from ``_consign_refund_requests``. Nothing is
        written; an item that cannot be given back raises a message for the
        cashier. Returns a list of (refund line, redeem movement, quantity).

        ``asked`` keeps the quantity per redemption line over several calls.
        """
        movement_model = self.env['loyalty.consign.movement'].sudo()
        refund_order = refund_order or self.browse()
        plan, taken = [], {}
        asked = {} if asked is None else asked
        for origin, quantity, refund_line in requests:
            # Cashiers cannot read the ledger, see _capture_consign_redemption.
            origin = origin.sudo()
            card, product = origin.consign_card_id, origin.product_id
            rounding = origin.product_uom_id.rounding
            names = {'item': product.display_name, 'customer': card.partner_id.name or ''}
            if origin.company_id != company:
                raise ValidationError(_(
                    '%(item)s was redeemed in another company and cannot be refunded here.', **names,
                ))
            if not allow_archived and not (card.active and card.program_id.active):
                raise ValidationError(_(
                    'The consignment card for %(item)s is archived, so nothing can be given back to it. '
                    'Ask a manager to restore the card, or remove this item from the refund.', **names,
                ))
            movements = movement_model.search([
                ('source_model', '=', 'pos.order'),
                ('source_res_id', '=', origin.order_id.id),
                ('movement_type', '=', 'redeem'),
                ('card_id', '=', card.id),
                ('product_id', '=', product.id),
            ], order='id desc')
            if not partner or card.partner_id != partner or movements.partner_id - partner:
                raise ValidationError(_(
                    '%(item)s was redeemed from a consignment card of %(customer)s. '
                    'Only an order of that customer can give it back.', **names,
                ))
            # Refunds paid before this feature gave nothing back, but their
            # quantity is used up as well.
            refunded = -sum(origin.refund_orderline_ids.filtered(
                lambda line: line.order_id != refund_order
                and line.order_id.state in ('paid', 'done', 'invoiced')
            ).mapped('qty'))
            asked[origin.id] = asked.get(origin.id, 0.0) + quantity
            remaining = quantity
            if float_compare(
                refunded + asked[origin.id], origin.qty, precision_rounding=rounding,
            ) <= 0:
                returned = dict(movement_model._read_group([
                    ('movement_type', '=', 'redeem_reversal'),
                    ('original_movement_id', 'in', movements.ids),
                ], ['original_movement_id'], ['quantity:sum']))
                for movement in movements:
                    part = float_round(min(
                        remaining,
                        movement.quantity - returned.get(movement, 0.0) - taken.get(movement.id, 0.0),
                    ), precision_rounding=rounding)
                    if float_compare(part, 0.0, precision_rounding=rounding) <= 0:
                        continue
                    taken[movement.id] = taken.get(movement.id, 0.0) + part
                    plan.append((refund_line, movement, part))
                    remaining = float_round(remaining - part, precision_rounding=rounding)
            if float_compare(remaining, 0.0, precision_rounding=rounding) > 0:
                raise ValidationError(_(
                    'This order cannot give back that much of %(item)s to the consignment card. '
                    'Lower the quantity, or remove this item from the refund.', **names,
                ))
        return plan

    def _return_consign_redemption(self):
        """Give refunded redemptions back to their card, once per refund order."""
        self.ensure_one()
        requests = self._consign_refund_requests()
        if not requests or self.env['loyalty.consign.movement'].sudo().search_count([
            ('source_model', '=', 'pos.order'),
            ('source_res_id', '=', self.id),
            ('movement_type', '=', 'redeem_reversal'),
        ], limit=1):
            return
        if self.uuid in (self.env.context.get('consign_refund_paid_uuids') or ()):
            return self._return_consign_redemption_paid_offline(requests)
        self._execute_consign_return(
            self._plan_consign_return(requests, self.partner_id, self.company_id, self)
        )

    def _execute_consign_return(self, plan, allow_archived=False):
        for refund_line, movement, quantity in plan:
            self.env['loyalty.consign.engine']._reverse_redeem(
                refund_line.refunded_orderline_id.order_id, self.partner_id, movement, quantity,
                'pos-refund-%s-line-%s-movement-%s' % (self.id, refund_line.id, movement.id),
                document=self, allow_inactive_card=allow_archived,
            )

    def _return_consign_redemption_paid_offline(self, requests):
        """The register was offline: the refund is done and cannot be refused.

        Refusing it would only keep this order and every later one of the
        register from being saved. The limits of the card stay the same: what
        cannot go back is left out. A note on the order and on the card says so.
        """
        asked = {}
        for request in requests:
            origin, quantity, _refund_line = request
            card = origin.sudo().consign_card_id
            archived = not (card.active and card.program_id.active)
            values = {
                'order': self.name,
                'quantity': formatLang(self.env, quantity, dp='Product Unit of Measure'),
                'item': origin.sudo().product_id.display_name,
                'card': card.code,
                'customer': card.partner_id.name or '',
            }
            try:
                with self.env.cr.savepoint():
                    self._execute_consign_return(self._plan_consign_return(
                        [request], self.partner_id, self.company_id, self,
                        allow_archived=True, asked=asked,
                    ), allow_archived=True)
            except UserError as error:
                note = _(
                    'Refund %(order)s was paid while the register was offline, so it could not be refused. '
                    '%(quantity)s × %(item)s was NOT given back to consignment card %(card)s of %(customer)s. '
                    'Reason: %(reason)s A manager can correct the card with "Adjust".',
                    reason=error.args[0], **values,
                )
            else:
                if not archived:
                    continue
                note = _(
                    'Refund %(order)s was paid while the register was offline. '
                    '%(quantity)s × %(item)s was given back to consignment card %(card)s of %(customer)s, '
                    'although the card or its program is archived. It stays archived.', **values,
                )
            for record in (self, card):
                # Not message_post: that fails for a cashier without an email address.
                record.sudo()._message_log(body=note)

    def _process_saved_order(self, draft):
        """Every payment ends here, in the POS as well as in the backend."""
        result = super()._process_saved_order(draft)
        if self.state in ('paid', 'done', 'invoiced'):
            self._return_consign_redemption()
        return result

    @api.model
    def _process_order(self, order, existing_order):
        """Persist lines first, then derive/capture trusted consign coverage atomically."""
        for name in _SERVER_ONLY_FIELDS:
            order.pop(name, None)
        if (
            existing_order and 'partner_id' in order
            and (order['partner_id'] or False) != existing_order.partner_id.id
        ):
            # The engine releases a Hold only for the customer it was made for.
            existing_order._release_consign_redemption()
        result = super()._process_order(order, existing_order)
        pos_order = self.browse(result) if isinstance(result, int) else result
        if pos_order:
            requests = pos_order._consign_requests_from_persisted_lines()
            if requests:
                # The authorization method enforces the feature flag. A
                # disabled config must never accept forged zero-priced intent.
                pos_order._authorize_consign_redemption()
                if pos_order.state in ('paid', 'done', 'invoiced'):
                    pos_order._capture_consign_redemption()
            elif pos_order.consign_state == 'authorized':
                hold = pos_order.consign_hold_id.sudo()
                if hold.state == 'active' and hold.partner_id != pos_order.partner_id:
                    raise ValidationError(_(
                        'The authorized consignment customer changed. Cancel '
                        'the order or restore the original customer before syncing.'
                    ))
                pos_order._release_consign_redemption()
        return result

    def action_pos_order_cancel(self):
        # Closing the register cancels every remaining draft in one call.
        for order in self:
            order._release_consign_redemption()
        return super().action_pos_order_cancel()
