from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged

from odoo.addons.woow_loyalty_consign_pos.tests.common import ConsignPosCommon


@tagged('post_install', '-at_install')
class TestPosConsignPopup(ConsignPosCommon):

    def test_quantity_buttons_step_by_whole_units(self):
        """Every default UoM is rounded to 0.01; the buttons used that as step."""
        self._issue({
            'Consign Tour Bottle': 12, 'Consign Tour Beans': 2.55, 'Consign Tour Six': 18,
        }, 'consign-popup-tour')
        self.config.with_user(self.cashier).open_ui()
        self.start_tour(
            f'/pos/ui?config_id={self.config.id}',
            'ConsignCardPopupQuantityTour', login='consign_tour_cashier',
        )

    def test_remaining_quantity_counts_the_current_order(self):
        """The dialog offered items again that the unpaid order already redeems."""
        card = self._issue({
            'Consign Tour Bottle': 3, 'Consign Tour Beans': 2.55,
        }, 'consign-popup-remaining')
        self.config.with_user(self.cashier).open_ui()
        self.start_tour(
            f'/pos/ui?config_id={self.config.id}',
            'ConsignCardPopupRemainingTour', login='consign_tour_cashier',
        )
        order = self.env['pos.order'].search([('config_id', '=', self.config.id)])
        self.assertRecordValues(order, [{'state': 'paid', 'consign_state': 'captured'}])
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=3, on_hold=0, available=0)
        self.assertBalance(card, 'Consign Tour Beans', redeemed=1.13, on_hold=0, available=1.42)
        self.assertEqual(self._holds(order).mapped('state'), ['released', 'released', 'captured'])

    def test_closing_the_register_cancels_several_drafts(self):
        """The closing popup cancels all drafts in one call."""
        card = self._issue({'Consign Tour Bottle': 3}, 'consign-close-register')
        self.config.with_user(self.cashier).open_ui()
        session = self.config.current_session_id
        self.start_tour(
            f'/pos/ui?config_id={self.config.id}',
            'ConsignCloseRegisterTour', login='consign_tour_cashier',
        )
        self.assertEqual(session.state, 'closed')
        orders = self.env['pos.order'].search([('session_id', '=', session.id)])
        self.assertRecordValues(orders, [{'state': 'cancel', 'consign_state': 'released'}] * 2)
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=0, on_hold=0, available=3)

    def test_numpad_does_not_change_a_consign_line(self):
        """Only the dialog knows what is available; payment refused the change."""
        card = self._issue(
            {'Consign Tour Bottle': 3, 'Consign Tour Beans': 2.55}, 'consign-numpad',
        )
        self.config.with_user(self.cashier).open_ui()
        self.start_tour(
            f'/pos/ui?config_id={self.config.id}',
            'ConsignLineNumpadTour', login='consign_tour_cashier',
        )
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=2, on_hold=0, available=1)
        self.assertBalance(card, 'Consign Tour Beans', redeemed=0, on_hold=0, available=2.55)

    def test_scan_when_the_order_has_everything(self):
        """An empty dialog said that nothing was left on the card."""
        card = self._issue({'Consign Tour Bottle': 3}, 'consign-scan')
        card.code = '044-consign-tour'
        self.config.with_user(self.cashier).open_ui()
        self.start_tour(
            f'/pos/ui?config_id={self.config.id}',
            'ConsignScanAllInOrderTour', login='consign_tour_cashier',
        )
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=3, on_hold=0, available=0)

    def test_quantities_sent_to_pos_have_no_float_noise(self):
        card = self._issue(
            {'Consign Tour Bottle': 1.1, 'Consign Tour Beans': 12}, 'consign-popup-noise',
        )
        engine = self.env['loyalty.consign.engine']
        hold = engine._authorize(self.partner, self.partner, [{
            'card_id': card.id, 'product_id': self.products['Consign Tour Beans'].id,
            'product_uom_id': self.env.ref('uom.product_uom_kgm').id, 'quantity': 1.13,
        }], 'consign-popup-noise-hold').hold_ids
        engine._capture(self.partner, self.partner, hold, 'consign-popup-noise-capture')

        # Plain floats give 12 - 1.13 == 10.870000000000001.
        payload = self.config.get_partner_consign_cards(self.partner.id)['payload']['cards'][0]
        self.assertEqual(
            sorted(line['qty_available'] for line in payload['lines']), [1.1, 10.87],
        )
        self.assertEqual(payload['total_available_qty'], 11.97)

    def test_used_up_item_with_float_residue_is_not_offered(self):
        card = self._issue({'Consign Tour Bottle': 0.8}, 'consign-popup-residue')
        engine = self.env['loyalty.consign.engine']
        for number, quantity in enumerate((0.1, 0.7)):
            hold = engine._authorize(self.partner, self.partner, [{
                'card_id': card.id, 'product_id': self.products['Consign Tour Bottle'].id,
                'quantity': quantity,
            }], f'consign-popup-residue-hold-{number}').hold_ids
            engine._capture(
                self.partner, self.partner, hold, f'consign-popup-residue-capture-{number}',
            )
        # 0.8 - (0.1 + 0.7) == 1.1102230246251565e-16
        self.assertGreater(card.consign_line_ids.qty_available, 0)
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=0.8, on_hold=0, available=0)

        listed = self.config.get_partner_consign_cards(self.partner.id)
        self.assertEqual(listed['payload']['cards'], [])
        scanned = self.config.use_consign_card_code(card.code, self.partner.id)
        self.assertTrue(scanned['successful'])
        self.assertEqual(scanned['payload']['lines'], [])

    def _holds(self, order):
        return self.env['loyalty.consign.hold'].search([
            ('source_model', '=', 'pos.order'), ('source_res_id', '=', order.id),
        ], order='id')

    def _offered(self, order=None):
        cards = self.config.with_user(self.cashier).get_partner_consign_cards(
            self.partner.id, order.id if order else False,
        )['payload']['cards']
        return [line['qty_available'] for card in cards for line in card['lines']]

    def test_changed_order_replaces_its_hold(self):
        card = self._issue({'Consign Tour Bottle': 3}, 'consign-order-replace')
        self.config.with_user(self.cashier).open_ui()
        order = self._sync(card=card, quantity=2)
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=0, on_hold=2, available=1)
        # The order's own hold is still available to it, not to another order.
        self.assertEqual(self._offered(order), [3])
        self.assertEqual(self._offered(), [1])
        scanned = self.config.with_user(self.cashier).use_consign_card_code(
            card.code, self.partner.id, order.id,
        )
        self.assertEqual(scanned['payload']['lines'][0]['qty_available'], 3)

        self._sync(order, card, 3)
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=0, on_hold=3, available=0)
        self.assertEqual(self._offered(order), [3])
        self.assertEqual(self._offered(), [])

        # The first quantity again must not bring its released hold back.
        self._sync(order, card, 2)
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=0, on_hold=2, available=1)
        self._sync(order)
        self.assertEqual(order.consign_state, 'released')
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=0, on_hold=0, available=3)

        self._sync(order, card, 2)
        self._sync(order, card, 2, state='paid')
        self.assertEqual(order.consign_state, 'captured')
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=2, on_hold=0, available=1)
        self.assertEqual(
            self._holds(order).mapped('state'),
            ['released', 'released', 'released', 'captured'],
        )
        self.assertEqual(self._offered(order), [1])

    def test_customer_change_gives_the_quantity_back(self):
        card = self._issue({'Consign Tour Bottle': 3}, 'consign-order-customer')
        self.config.with_user(self.cashier).open_ui()
        order = self._sync(card=card, quantity=2)
        other = self.env['res.partner'].create({'name': 'Consign Tour Other'})
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._sync(order, card, 2, partner_id=other.id)
        self.env.invalidate_all()
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=0, on_hold=2, available=1)

        self._sync(order, partner_id=other.id)
        self.assertEqual(order.partner_id, other)
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=0, on_hold=0, available=3)

    def test_overdue_hold_is_renewed_by_going_to_payment_again(self):
        card = self._issue({'Consign Tour Bottle': 3}, 'consign-order-overdue')
        self.config.with_user(self.cashier).open_ui()
        order = self._sync(card=card, quantity=2)
        self.env.flush_all()
        self.env.cr.execute(
            'UPDATE loyalty_consign_hold SET expires_at = %s WHERE id = %s',
            (fields.Datetime.now() - timedelta(minutes=1), order.consign_hold_id.id),
        )
        self.env.invalidate_all()
        # Payment on an expired reservation stays refused.
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._sync(order, card, 2, state='paid')
        self.env.invalidate_all()
        self._sync(order, card, 2)
        self.assertEqual(self._holds(order).mapped('state'), ['expired', 'active'])
        self._sync(order, card, 2, state='paid')
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=2, on_hold=0, available=1)

    def test_cancel_several_orders_at_once(self):
        card = self._issue({'Consign Tour Bottle': 3}, 'consign-cancel-several')
        self.config.with_user(self.cashier).open_ui()
        first = self._sync(card=card, quantity=1)
        second = self._sync(card=card, quantity=1)
        paid = self._sync(card=card, quantity=1, state='paid')
        plain = self._sync() | self._sync()
        orders = first | second | paid | plain
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=1, on_hold=2, available=0)

        result = plain[0].with_user(self.cashier).action_pos_order_cancel()
        self.assertEqual([row['id'] for row in result['pos.order']], plain[0].ids)

        # One order out of the cashier's reach refuses the whole call.
        rule = self.env['ir.rule'].create({
            'name': 'Hide the second order', 'model_id': self.env.ref('point_of_sale.model_pos_order').id,
            'domain_force': [('id', '!=', second.id)],
        })
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            orders.with_user(self.cashier).action_pos_order_cancel()
        self.env.invalidate_all()
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=1, on_hold=2, available=0)
        rule.unlink()

        orders.with_user(self.cashier).action_pos_order_cancel()
        self.assertRecordValues(orders, [
            {'state': 'cancel', 'consign_state': 'released'},
            {'state': 'cancel', 'consign_state': 'released'},
            {'state': 'paid', 'consign_state': 'captured'},
            {'state': 'cancel', 'consign_state': 'none'},
            {'state': 'cancel', 'consign_state': 'none'},
        ])
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=1, on_hold=0, available=2)
