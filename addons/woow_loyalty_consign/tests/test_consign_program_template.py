from ast import literal_eval

from lxml import etree

from odoo import Command
from odoo.tests import Form, TransactionCase, new_test_user, tagged

VIEW = 'woow_loyalty_consign.loyalty_program_consign_view_form'


@tagged('post_install', '-at_install')
class TestConsignProgramTemplate(TransactionCase):
    """The notification template picked on a consignment program is kept and used."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = new_test_user(
            cls.env, login='consign.program.manager',
            groups='base.group_user,sales_team.group_sale_manager',
        )
        cls.template = cls.env.ref('woow_loyalty_consign.mail_template_consign_card')
        cls.other_template = cls.template.copy({'name': 'Another Consignment Notice'})
        cls.product = cls.env['product.product'].create({
            'name': 'Program Template Product', 'type': 'service',
        })
        cls.customer = cls.env['res.partner'].create({
            'name': 'Program Template Customer', 'email': 'template@example.test',
        })

    def _program(self, **values):
        return self.env['loyalty.program'].create({
            'name': 'Program With Template',
            'program_type': 'consign',
            'company_id': self.env.company.id,
            'consign_grant_rule_ids': [Command.create({
                'trigger_product_id': self.product.id,
                'grant_line_ids': [Command.create({
                    'entitlement_product_id': self.product.id,
                    'product_uom_id': self.product.uom_id.id,
                    'quantity': 1,
                })],
            })],
            **values,
        })

    def _pick(self, program, template):
        """As a sales manager does it on the form."""
        with Form(program.with_user(self.manager), view=VIEW) as form:
            form.mail_template_id = template
        self.env.flush_all()
        self.env.invalidate_all()

    def _notices(self, program):
        card = self.env['loyalty.card'].create({
            'program_id': program.id, 'partner_id': self.customer.id,
        })
        return self.env['mail.mail'].sudo().search_count([
            ('model', '=', 'loyalty.card'), ('res_id', '=', card.id),
        ])

    def test_picked_on_the_form(self):
        program = self._program()
        self.assertFalse(program.mail_template_id)
        self.assertFalse(self._notices(program))

        self._pick(program, self.template)
        plan = program.communication_plan_ids
        self.assertEqual((plan.trigger, plan.mail_template_id), ('create', self.template))
        self.assertEqual(program.mail_template_id, self.template)
        self.assertEqual(self._notices(program), 1)

        self._pick(program, self.other_template)
        self.assertEqual(program.communication_plan_ids, plan)
        self.assertEqual(program.mail_template_id, self.other_template)

        self._pick(program, self.env['mail.template'])
        self.assertFalse(program.communication_plan_ids)
        self.assertFalse(self._notices(program))

    def test_given_when_created(self):
        program = self._program(mail_template_id=self.template.id)
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(program.communication_plan_ids.mail_template_id, self.template)
        self.assertEqual(program.communication_plan_ids.trigger, 'create')

    def test_only_card_templates_are_offered(self):
        """Any other template would write to the customer about an unrelated record."""
        arch = self.env['loyalty.program'].get_view(self.env.ref(VIEW).id, 'form')['arch']
        [field] = etree.fromstring(arch).xpath(
            "//field[@name='mail_template_id'][not(ancestor::field)]")
        self.assertEqual(literal_eval(field.get('domain')), [('model', '=', 'loyalty.card')])
