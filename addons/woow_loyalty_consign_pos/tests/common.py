import uuid

from odoo import Command, fields
from odoo.tests import HttpCase


class ConsignPosCommon(HttpCase):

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

    def assertBalance(self, card, name, redeemed, on_hold, available):
        line = card.consign_line_ids.filtered(
            lambda item: item.product_id == self.products[name]
        )
        self.assertAlmostEqual(line.qty_redeemed, redeemed, 6)
        self.assertAlmostEqual(line.qty_on_hold, on_hold, 6)
        self.assertAlmostEqual(line.qty_available, available, 6)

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
        payload = self._order_payload(order, lines, **values)
        data = self.env['pos.order'].with_user(self.cashier).sync_from_ui([payload])
        return self.env['pos.order'].browse(data['pos.order'][0]['id'])

    def _order_payload(self, order=None, lines=(), **values):
        return {
            'uuid': order.uuid if order else f'consign-order-{uuid.uuid4()}',
            'name': 'Consign Order', 'access_token': False, 'state': 'draft',
            'session_id': self.config.current_session_id.id,
            'partner_id': self.partner.id, 'user_id': self.cashier.id,
            'date_order': fields.Datetime.to_string(fields.Datetime.now()),
            'amount_tax': 0, 'amount_total': 0, 'amount_paid': 0, 'amount_return': 0,
            'last_order_preparation_change': '{}', 'to_invoice': False,
            'payment_ids': [], 'lines': list(lines),
            'consign_hold_id': False, 'consign_authorize_operation_id': False,
            'consign_capture_operation_id': False,
            'consign_allocation_hash': order.consign_allocation_hash if order else False,
            'consign_state': order.consign_state if order else False,
            **values,
        }
