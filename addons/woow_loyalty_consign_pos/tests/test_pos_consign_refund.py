import uuid
from datetime import timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged

from odoo.addons.woow_loyalty_consign_pos.tests.common import ConsignPosCommon


@tagged('post_install', '-at_install')
class TestPosConsignRefund(ConsignPosCommon):
    """A refunded redemption goes back to the card, exactly once."""

    def _open(self, quantities=None, key='consign-refund'):
        card = self._issue(quantities or {'Consign Tour Bottle': 5}, key)
        self.config.with_user(self.cashier).open_ui()
        return card

    def _line(self, name, quantity, **values):
        return Command.create({
            'uuid': f'consign-line-{uuid.uuid4()}', 'product_id': self.products[name].id,
            'qty': quantity, 'price_unit': 0, 'price_subtotal': 0, 'price_subtotal_incl': 0,
            'tax_ids': [], **values,
        })

    def _redeem(self, card, *items):
        """Pay an order that redeems (product name, quantity) items."""
        return self._send(lines=[
            self._line(
                name, quantity, consign_card_id=card.id,
                consign_covered_qty=quantity, is_consign_redemption=True,
            ) for name, quantity in items
        ])

    def _refund_payload(self, *items, **values):
        """What the POS sends for a refund: no trace of the card."""
        return self._order_payload(lines=[
            self._line(line.product_id.name, -quantity, refunded_orderline_id=line.id)
            for line, quantity in items
        ], **{'state': 'paid', **values})

    def _send(self, payload=None, paid_offline=False, **values):
        payload = payload or self._order_payload(**{'state': 'paid', **values})
        # The server empties the payload it is given.
        payload = {**payload, 'lines': [(c[0], c[1], dict(c[2])) for c in payload['lines']]}
        orders = self.env['pos.order'].with_user(self.cashier)
        if paid_offline:
            orders = orders.with_context(consign_refund_paid_uuids=[payload['uuid']])
        data = orders.sync_from_ui([payload])
        self.env.invalidate_all()
        return self.env['pos.order'].browse(data['pos.order'][0]['id'])

    def _refund(self, *items, **values):
        return self._send(self._refund_payload(*items, **values))

    def _refused(self, message, *items, **values):
        with self.assertRaisesRegex(ValidationError, message), self.env.cr.savepoint():
            self._refund(*items, **values)
        self.env.invalidate_all()

    def _returns(self, card):
        return card.consign_movement_ids.filtered(
            lambda movement: movement.movement_type == 'redeem_reversal'
        ).sorted('id')

    def _check(self, *items, partner=None):
        return self.config.with_user(self.cashier).check_consign_refund(
            [[line.id, quantity] for line, quantity in items], (partner or self.partner).id,
        )

    def assertAvailable(self, card, available, name='Consign Tour Bottle'):
        line = card.consign_line_ids.filtered(lambda item: item.product_id == self.products[name])
        self.assertAlmostEqual(line.qty_available, available, 6)

    def test_partial_refunds_up_to_what_was_redeemed(self):
        card = self._open()
        order = self._redeem(card, ('Consign Tour Bottle', 5))
        self.assertAvailable(card, 0)
        first = self._refund((order.lines, 2))
        self.assertAvailable(card, 2)
        self.assertEqual(card.consign_line_ids.state, 'active')
        entry = self._returns(card)
        self.assertRecordValues(entry, [{
            'source_model': 'pos.order', 'source_res_id': first.id,
            'source_name': first.display_name, 'quantity': 2,
            'original_movement_id': order.consign_capture_operation_id.movement_ids.id,
        }])
        self.assertIn('REFUND', entry.source_name)

        self._refused('that much of Consign Tour Bottle', (order.lines, 4))
        self.assertAvailable(card, 2)
        second = self._refund((order.lines, 3))
        self.assertAvailable(card, 5)
        self.assertEqual(self._returns(card).mapped('source_res_id'), [first.id, second.id])
        self._refused('that much of Consign Tour Bottle', (order.lines, 0.01))

        # What came back can be redeemed and refunded again.
        again = self._redeem(card, ('Consign Tour Bottle', 5))
        self.assertAvailable(card, 0)
        self._refund((again.lines, 5))
        self.assertAvailable(card, 5)

    def test_repeated_sync_gives_back_once(self):
        card = self._open()
        order = self._redeem(card, ('Consign Tour Bottle', 3))
        payload = self._refund_payload((order.lines, 2))
        refund = self._send(payload)
        self.assertEqual(self._send(payload), refund)
        refund.with_user(self.cashier)._process_saved_order(False)
        self.assertAvailable(card, 4)
        self.assertEqual(len(self._returns(card)), 1)

    def test_unpaid_and_cancelled_refunds_change_nothing(self):
        card = self._open()
        order = self._redeem(card, ('Consign Tour Bottle', 3))
        payload = self._refund_payload((order.lines, 3), state='draft')
        refund = self._send(payload)
        self.assertEqual(refund.state, 'draft')
        self.assertAvailable(card, 2)
        refund.with_user(self.cashier).action_pos_order_cancel()
        self.assertAvailable(card, 2)
        self.assertFalse(self._returns(card))

        # The next refund is paid after being saved first.
        payload = self._refund_payload((order.lines, 3), state='draft')
        refund = self._send(payload)
        self._send({**payload, 'state': 'paid', 'lines': []})
        self.assertEqual(refund.state, 'paid')
        self.assertAvailable(card, 5)

    def test_several_items_and_a_paid_line(self):
        card = self._open({'Consign Tour Bottle': 5, 'Consign Tour Beans': 2.55})
        order = self._send(lines=[
            self._line(name, quantity, consign_card_id=card.id, consign_covered_qty=quantity,
                       is_consign_redemption=True)
            for name, quantity in (
                ('Consign Tour Bottle', 1), ('Consign Tour Beans', 2.3), ('Consign Tour Bottle', 3),
            )
        ] + [self._line(
            'Consign Tour Six', 6, price_unit=10, price_subtotal=60, price_subtotal_incl=60,
        )], amount_total=60, amount_paid=60, payment_ids=self._payment(60))
        one, beans, three, paid = order.lines.sorted('id')
        payload = self._refund_payload(
            (one, 1), (beans, 1.13), (three, 2), (paid, 6),
            amount_total=-60, amount_paid=-60, payment_ids=self._payment(-60),
        )
        payload['lines'][3][2].update(price_unit=10, price_subtotal=-60, price_subtotal_incl=-60)
        refund = self._send(payload)
        self.assertRecordValues(refund, [{'state': 'paid', 'amount_total': -60, 'amount_paid': -60}])
        self.assertAvailable(card, 4)
        self.assertAvailable(card, 1.38, 'Consign Tour Beans')
        # Refunding only the paid line leaves the card alone; one line cannot
        # give back what another one redeemed.
        self.assertFalse(self._refund((paid, 0)).consign_capture_operation_id)
        self._refused('that much of Consign Tour Bottle', (one, 1))
        self._refund((three, 1))
        self.assertAvailable(card, 5)

    def _payment(self, amount):
        method = self.config.payment_method_ids.filtered(lambda item: item.type != 'pay_later')[0]
        return [Command.create({
            'uuid': str(uuid.uuid4()), 'amount': amount, 'payment_method_id': method.id,
            'name': fields.Datetime.to_string(fields.Datetime.now()),
        })]

    def test_redemption_from_two_deposits(self):
        card = self._open({'Consign Tour Bottle': 3})
        self.env['loyalty.consign.engine']._issue(
            source=self.partner, partner=self.partner, program=card.program_id,
            grants=[{'product': self.products['Consign Tour Bottle'], 'quantity': 3}],
            idempotency_key='consign-refund-second-deposit',
        )
        order = self._redeem(card, ('Consign Tour Bottle', 5))
        taken = order.consign_capture_operation_id.movement_ids.sorted('id')
        self.assertEqual(taken.mapped('quantity'), [3, 2])
        self._refund((order.lines, 3))
        self.assertAvailable(card, 4)
        self.assertEqual(
            [(item.original_movement_id, item.quantity) for item in self._returns(card)],
            [(taken[1], 2), (taken[0], 1)],
        )
        self._refund((order.lines, 2))
        self.assertAvailable(card, 6)

    def test_archived_card_or_program(self):
        card = self._open()
        order = self._redeem(card, ('Consign Tour Bottle', 5))
        for record in (card, card.program_id):
            record.active = False
            self._refused('is archived', (order.lines, 1))
            result = self._check((order.lines, 1))
            self.assertFalse(result['successful'])
            self.assertIn('is archived', result['payload']['error_message'])
            record.active = True
        card.active = True
        self._refund((order.lines, 1))
        self.assertAvailable(card, 1)

    def test_expired_card_takes_it_back_and_says_so(self):
        card = self._open()
        order = self._redeem(card, ('Consign Tour Bottle', 5))
        result = self._check((order.lines, 2))
        self.assertTrue(result['successful'])
        self.assertFalse(result['payload']['expired'])
        self.assertIn('Consign Tour Customer: Consign Tour Bottle × 2', result['payload']['message'])
        card.expiration_date = fields.Date.today() - timedelta(days=3)
        result = self._check((order.lines, 2))
        self.assertTrue(result['payload']['expired'])
        self.assertIn('This card expired on', result['payload']['message'])
        self.assertAvailable(card, 0)
        self._refund((order.lines, 2))
        self.assertAvailable(card, 2)

    def test_card_of_another_customer(self):
        card = self._open()
        order = self._redeem(card, ('Consign Tour Bottle', 5))
        other = self.env['res.partner'].create({'name': 'Consign Tour Other'})
        for partner in (other.id, False):
            self._refused('a consignment card of Consign Tour Customer', (order.lines, 1), partner_id=partner)
        result = self._check((order.lines, 1), partner=other)
        self.assertIn('Consign Tour Customer', result['payload']['error_message'])
        # The card itself moved to another customer after the redemption.
        card.partner_id = other
        self._refused('a consignment card of Consign Tour Other', (order.lines, 1))

    def test_check_does_not_read_orders_out_of_reach(self):
        card = self._open()
        order = self._redeem(card, ('Consign Tour Bottle', 1))
        self.env['ir.rule'].create({
            'name': 'Hide the line',
            'model_id': self.env.ref('point_of_sale.model_pos_order_line').id,
            'domain_force': [('id', '!=', order.lines.id)],
        })
        with self.assertRaises(AccessError):
            self._check((order.lines, 1))

    def test_refund_in_the_backend(self):
        card = self._open()
        order = self._redeem(card, ('Consign Tour Bottle', 5))
        self._refund((order.lines, 1))
        manager = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Consign Tour Manager', 'login': 'consign_tour_manager',
            'lang': 'en_US',
            'email': 'consign_tour_manager@example.com',
            'groups_id': [Command.set([
                self.env.ref('base.group_user').id,
                self.env.ref('point_of_sale.group_pos_manager').id,
            ])],
        })
        refund = self.env['pos.order'].browse(order.with_user(manager).with_context(lang='en_US').refund()['res_id'])
        self.assertRecordValues(refund.lines, [{
            'qty': -4, 'consign_card_id': False, 'is_consign_redemption': False,
            'customer_note': 'Goes back to the consignment card',
        }])
        self.assertAvailable(card, 1)
        self.env['pos.make.payment'].with_user(manager).with_context(
            active_id=refund.id, active_ids=refund.ids,
        ).create({'payment_method_id': self.config.payment_method_ids[0].id}).check()
        self.assertEqual(refund.state, 'paid')
        self.assertAvailable(card, 5)

    def test_refunds_paid_before_this_feature(self):
        card = self._open()
        order = self._redeem(card, ('Consign Tour Bottle', 5))
        with patch.object(type(self.env['pos.order']), '_return_consign_redemption', lambda order: None):
            self._refund((order.lines, 2))
        self.assertAvailable(card, 0)
        # Their quantity stays used up; only the rest can still go back.
        self._refused('that much of Consign Tour Bottle', (order.lines, 4))
        self._refund((order.lines, 3))
        self.assertAvailable(card, 3)

    def test_draft_refund_line_with_a_copied_card(self):
        """The backend used to copy the card to the refund line."""
        card = self._open()
        order = self._redeem(card, ('Consign Tour Bottle', 5))
        payload = self._refund_payload((order.lines, 2))
        payload['lines'][0][2].update(
            consign_card_id=card.id, consign_covered_qty=5, is_consign_redemption=True,
        )
        refund = self._send(payload)
        self.assertEqual(refund.consign_state, 'none')
        self.assertAvailable(card, 2)

        # Neither a negative line without an origin nor a positive one with it
        # gets around the redemption checks.
        payload = self._refund_payload((order.lines, 1))
        payload['lines'][0][2].update(
            consign_card_id=card.id, is_consign_redemption=True, refunded_orderline_id=False,
        )
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._send(payload)
        payload = self._refund_payload((order.lines, -3))
        payload['lines'][0][2].update(
            consign_card_id=card.id, consign_covered_qty=3, is_consign_redemption=True,
        )
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._send(payload)

    def test_refund_at_the_till(self):
        # The payment methods of the database have other names and may be missing.
        self.config.payment_method_ids = self.env['pos.payment.method'].create({
            'name': 'Consign Tour Method', 'journal_id': self.env['account.journal'].create({
                'name': 'Consign Tour Bank', 'type': 'bank', 'code': 'CTB',
            }).id,
        })
        card = self._open()
        self.products['Consign Tour Six'].write({'list_price': 10, 'taxes_id': False})
        self.start_tour(
            f'/pos/ui?config_id={self.config.id}', 'ConsignRefundTour', login='consign_tour_cashier',
        )
        self.assertBalance(card, 'Consign Tour Bottle', redeemed=3, on_hold=0, available=4)
        refund = self.env['pos.order'].browse(self._returns(card).source_res_id)
        self.assertEqual(refund.user_id, self.cashier)
        self.assertEqual(sorted(refund.lines.mapped('qty')), [-6, -2])

        card.active = False
        self.start_tour(
            f'/pos/ui?config_id={self.config.id}', 'ConsignRefundArchivedTour',
            login='consign_tour_cashier',
        )
        self.assertEqual(len(self._returns(card)), 1)

    def _offline(self, *items, **values):
        """A refund that was already handed over when the server first sees it."""
        return self._send(self._refund_payload(*items, **values), paid_offline=True)

    def _notes(self, record):
        return [
            message.body.striptags() for message in record.message_ids.sorted('id')
            if 'while the register was offline' in (message.body or '')
        ]

    def test_offline_refund_to_an_archived_card_or_program(self):
        # Cashiers often have no email address; a note must not need one.
        self.cashier.email = False
        card = self._open()
        order = self._redeem(card, ('Consign Tour Bottle', 5))
        for number, record in enumerate((card, card.program_id), 1):
            record.active = False
            self._refused('is archived', (order.lines, 1))
            payload = self._refund_payload((order.lines, 1))
            refund = self._send(payload, paid_offline=True)
            self.assertEqual(self._send(payload, paid_offline=True), refund)
            self.assertEqual(refund.state, 'paid')
            self.assertFalse(record.active)
            self.assertAvailable(card, number)
            self.assertEqual(self._returns(card)[-1].source_res_id, refund.id)
            self.assertEqual(len(self._returns(card)), number)
            note, = self._notes(refund)
            self.assertEqual(self._notes(card)[-1], note)
            self.assertEqual(len(self._notes(card)), number)
            for part in (refund.name, '1.00 × Consign Tour Bottle', 'was given back', card.code,
                         'Consign Tour Customer', 'archived'):
                self.assertIn(part, note)
            record.active = True
        # Nothing special to report without an archived card.
        refund = self._offline((order.lines, 1))
        self.assertAvailable(card, 3)
        self.assertFalse(self._notes(refund))

    def test_offline_refund_never_gives_back_too_much(self):
        """Two registers refunded the same line; only the first one counts."""
        card = self._open({'Consign Tour Bottle': 5, 'Consign Tour Beans': 2})
        order = self._redeem(card, ('Consign Tour Bottle', 5), ('Consign Tour Beans', 2))
        bottles, beans = order.lines.sorted('id')
        self._refund((bottles, 3))
        self._refused('that much of Consign Tour Bottle', (bottles, 3))
        payload = self._refund_payload((bottles, 3), (beans, 1))
        refund = self._send(payload, paid_offline=True)
        self.assertEqual(self._send(payload, paid_offline=True), refund)
        self.assertEqual(refund.state, 'paid')
        self.assertAvailable(card, 3)
        # The other item of the same refund is not affected.
        self.assertAvailable(card, 1, 'Consign Tour Beans')
        note, = self._notes(refund)
        self.assertEqual(self._notes(card), [note])
        for part in (refund.name, '3.00 × Consign Tour Bottle', 'was NOT given back', card.code,
                     'cannot give back that much'):
            self.assertIn(part, note)
        self._offline((bottles, 5))
        self.assertAvailable(card, 3)

    def test_offline_refund_for_another_customer(self):
        card = self._open()
        order = self._redeem(card, ('Consign Tour Bottle', 5))
        other = self.env['res.partner'].create({'name': 'Consign Tour Other'})
        refund = self._offline((order.lines, 1), partner_id=other.id)
        self.assertEqual(refund.state, 'paid')
        self.assertIn('Only an order of that customer', self._notes(refund)[0])
        card.partner_id = other
        self._offline((order.lines, 1))
        self.assertEqual(len(self._notes(card)), 2)
        self.assertFalse(self._returns(card))

    def test_connection_lost_while_paying_the_refund(self):
        """The card is archived before the register is online again."""
        self.config.payment_method_ids = self.env['pos.payment.method'].create({
            'name': 'Consign Tour Method', 'journal_id': self.env['account.journal'].create({
                'name': 'Consign Tour Bank', 'type': 'bank', 'code': 'CTB',
            }).id,
        })
        self.products['Consign Tour Six'].write({'list_price': 10, 'taxes_id': False})
        card = self._open()
        self._send(name='Order 00001-001-0001', lines=[self._line(
            'Consign Tour Bottle', 5, consign_card_id=card.id, consign_covered_qty=5,
            is_consign_redemption=True,
        )])

        def archive(config):
            card.with_env(config.sudo().env).active = False
            return True

        with patch.object(type(self.config), 'consign_tour_meanwhile', archive, create=True):
            self.start_tour(
                f'/pos/ui?config_id={self.config.id}', 'ConsignRefundOfflineTour',
                login='consign_tour_cashier',
            )
        self.assertFalse(card.active)
        self.assertAvailable(card, 2)
        refund = self.env['pos.order'].browse(self._returns(card).source_res_id)
        self.assertEqual(len(self._notes(refund)), 1)
        orders = refund.session_id.order_ids.sorted('id')
        self.assertEqual(orders.mapped('state'), ['paid'] * 4)
        self.assertEqual(orders.mapped('amount_total'), [0, 0, 10, 10])
