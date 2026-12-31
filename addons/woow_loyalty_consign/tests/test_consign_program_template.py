from ast import literal_eval

from lxml import etree

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

VIEW = 'woow_loyalty_consign.loyalty_program_consign_view_form'
ACTION = 'woow_loyalty_consign.loyalty_program_consign_action'


@tagged('post_install', '-at_install')
class TestConsignProgramTemplate(TransactionCase):
    """A consignment program can be saved from its form, with the notification template."""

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

    def _new_from_the_menu(self):
        """As a sales manager does it: Consignment Programs > New."""
        action = self.env['ir.actions.act_window']._for_xml_id(ACTION)
        [view_id] = [view_id for view_id, mode in action['views'] if mode == 'form']
        self.assertEqual(view_id, self.env.ref(VIEW).id)
        form = Form(
            self.env['loyalty.program'].with_user(self.manager).with_context(
                **literal_eval(action['context'])),
            view=view_id,
        )
        form.name = 'Program From The Menu'
        return form

    def _save(self, form):
        program = self.env['loyalty.program'].browse(form.save().id)
        self.env.flush_all()
        self.env.invalidate_all()
        return program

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

    def test_new_from_the_menu(self):
        """Odoo wants a reward on every program; a consignment program has none."""
        form = self._new_from_the_menu()
        with form.consign_grant_rule_ids.new() as rule:
            rule.trigger_product_id = self.product
            with rule.grant_line_ids.new() as line:
                line.entitlement_product_id = self.product
                line.quantity = 2
        program = self._save(form)
        self.assertEqual(program.program_type, 'consign')
        self.assertEqual((program.applies_on, program.trigger), ('future', 'auto'))
        self.assertFalse(program.reward_ids)
        self.assertFalse(program.rule_ids)
        self.assertEqual(program.consign_grant_rule_ids.trigger_product_id, self.product)
        self.assertEqual(program.consign_grant_rule_ids.grant_line_ids.quantity, 2)

        with Form(program.with_user(self.manager), view=VIEW) as form:
            form.name = 'Renamed'
        self.assertEqual(program.name, 'Renamed')

    def test_new_from_the_menu_notifies(self):
        """The template the form fills in is kept; cleared before saving, nothing is sent."""
        form = self._new_from_the_menu()
        self.assertEqual(form.mail_template_id, self.template)
        program = self._save(form)
        self.assertEqual(program.mail_template_id, self.template)
        self.assertEqual(program.communication_plan_ids.trigger, 'create')
        self.assertEqual(self._notices(program), 1)

        form = self._new_from_the_menu()
        form.mail_template_id = self.env['mail.template']
        program = self._save(form)
        self.assertFalse(program.communication_plan_ids)
        self.assertFalse(self._notices(program))

    def test_duplicate(self):
        """Archived, because two active programs cannot share a trigger product."""
        copy = self._program(active=False).copy()
        self.assertEqual(copy.program_type, 'consign')
        self.assertEqual(copy.consign_grant_rule_ids.trigger_product_id, self.product)
        self.assertFalse(copy.reward_ids)

    def test_other_programs_still_need_a_reward(self):
        programs = self.env['loyalty.program']
        message = 'at least one reward'
        with self.assertRaises(ValidationError) as error:
            programs.create({'name': 'No Reward', 'program_type': 'promotion', 'reward_ids': []})
        self.assertIn(message, str(error.exception))
        # Neither does a consignment program that becomes another type.
        program = programs.create({'name': 'Was Consignment', 'program_type': 'consign'})
        with self.assertRaises(ValidationError) as error:
            program.write({'program_type': 'promotion', 'reward_ids': [Command.clear()]})
        self.assertIn(message, str(error.exception))

    def test_only_card_templates_are_offered(self):
        """Any other template would write to the customer about an unrelated record."""
        arch = self.env['loyalty.program'].get_view(self.env.ref(VIEW).id, 'form')['arch']
        [field] = etree.fromstring(arch).xpath(
            "//field[@name='mail_template_id'][not(ancestor::field)]")
        self.assertEqual(literal_eval(field.get('domain')), [('model', '=', 'loyalty.card')])
