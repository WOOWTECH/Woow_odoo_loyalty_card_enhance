import uuid
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestPosConsignPopup(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The tours look for English labels; a zh_TW-only site has en_US archived.
        cls.env['res.lang']._activate_lang('en_US')
        cls.env.company.email = 'shop@example.com'
        cls.cashier = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Consign Tour Cashier',
            'login': 'consign_tour_cashier',
            'password': 'consign_tour_cashier',
            'email': 'consign_tour_cashier@example.com',
            'lang': 'en_US',
            'groups_id': [Command.set([
                cls.env.ref('base.group_user').id,
                cls.env.ref('point_of_sale.group_pos_user').id,
            ])],
        })
        cls.config = cls.env['pos.config'].create({
            'name': 'Consign Tour Shop', 'enable_consign_redemption': True,
        })
        six = cls.env['uom.uom'].create({
            'name': 'Six-pack bottle', 'uom_type': 'reference', 'rounding': 6,
            'category_id': cls.env['uom.category'].create({'name': 'Six-pack'}).id,
        })
        cls.products = {
            name: cls._product(name, uom)
            for name, uom in (
                ('Consign Tour Bottle', cls.env.ref('uom.product_uom_unit')),
                ('Consign Tour Beans', cls.env.ref('uom.product_uom_kgm')),
                ('Consign Tour Six', six),
            )
        }
        cls.partner = cls.env['res.partner'].create({
            'name': 'Consign Tour Customer', 'company_id': cls.env.company.id,
        })

    @classmethod
    def _product(cls, name, uom):
        return cls.env['product.product'].create({
            'name': name, 'type': 'service', 'available_in_pos': True,
            'uom_id': uom.id, 'uom_po_id': uom.id,
        })

    def _issue(self, quantities, key):
        program = self.env['loyalty.program'].create({
            'name': 'Consign Tour Program', 'program_type': 'consign',
            'company_id': self.env.company.id,
            'currency_id': self.env.company.currency_id.id,
        })
        return self.env['loyalty.consign.engine'].with_context(loyalty_no_mail=True)._issue(
            source=self.partner, partner=self.partner, program=program,
            grants=[
                {'product': self.products[name], 'quantity': quantity}
                for name, quantity in quantities.items()
            ],
            idempotency_key=key,
        ).movement_ids.card_id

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

    def assertBalance(self, card, name, redeemed, on_hold, available):
        line = card.consign_line_ids.filtered(
            lambda item: item.product_id == self.products[name]
        )
        self.assertAlmostEqual(line.qty_redeemed, redeemed, 6)
        self.assertAlmostEqual(line.qty_on_hold, on_hold, 6)
        self.assertAlmostEqual(line.qty_available, available, 6)

    def _holds(self, order):
        return self.env['loyalty.consign.hold'].search([
            ('source_model', '=', 'pos.order'), ('source_res_id', '=', order.id),
        ], order='id')

    def _sync(self, order=None, card=None, quantity=0, **values):
        """Send an order as the cashier's POS does: complete, with its own copy
        of the server fields (a relation it cannot load is sent as False)."""
        lines = [Command.delete(line.id) for line in order.lines] if order else []
        if quantity:
            product = self.products['Consign Tour Bottle']
            lines.append(Command.create({
                'uuid': f'consign-line-{uuid.uuid4()}', 'product_id': product.id,
                'qty': quantity, 'price_unit': 0,
                'price_subtotal': 0, 'price_subtotal_incl': 0, 'tax_ids': [],
                'consign_card_id': card.id, 'consign_covered_qty': quantity,
                'is_consign_redemption': True,
            }))
        payload = {
            'uuid': order.uuid if order else f'consign-order-{uuid.uuid4()}',
            'name': 'Consign Order', 'access_token': False, 'state': 'draft',
            'session_id': self.config.current_session_id.id,
            'partner_id': self.partner.id, 'user_id': self.cashier.id,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'amount_tax': 0, 'amount_total': 0, 'amount_paid': 0, 'amount_return': 0,
            'last_order_preparation_change': '{}', 'to_invoice': False,
            'payment_ids': [], 'lines': lines,
            'consign_hold_id': False, 'consign_authorize_operation_id': False,
            'consign_capture_operation_id': False,
            'consign_allocation_hash': order.consign_allocation_hash if order else False,
            'consign_state': order.consign_state if order else False,
            **values,
        }
        data = self.env['pos.order'].with_user(self.cashier).sync_from_ui([payload])
        return self.env['pos.order'].browse(data['pos.order'][0]['id'])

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
