from odoo import Command
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestPosConsignPopup(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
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
