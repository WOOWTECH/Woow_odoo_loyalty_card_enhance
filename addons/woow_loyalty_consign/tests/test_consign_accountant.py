from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError
from odoo.service.model import get_public_method
from odoo.tests import Form, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestConsignAccountant(AccountTestInvoicingCommon):
    """Payments are settled by people who have accounting rights and nothing else."""

    @classmethod
    def get_default_groups(cls):
        # The user who prepares the data; never the one who settles the invoice.
        return super().get_default_groups() | cls.env.ref(
            'woow_loyalty_consign.group_consign_manager'
        )

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = cls.env['res.partner'].create({
            'name': 'Settled Customer', 'email': 'settled@example.test',
        })
        cls.trigger, cls.entitlement, cls.ordinary = cls.env['product.product'].create([{
            'name': name, 'type': 'service', 'list_price': 100,
            'invoice_policy': 'order', 'taxes_id': [Command.clear()],
        } for name in ('Settled Trigger', 'Settled Entitlement', 'Ordinary Product')])
        cls.program = cls._program(cls.env.company)
        cls.accountant = cls._accountant('consign.accountant', cls.env.company)

    @classmethod
    def _accountant(cls, login, companies):
        return new_test_user(
            cls.env, login=login, groups='base.group_user,account.group_account_invoice',
            company_id=companies[0].id, company_ids=[Command.set(companies.ids)],
        )

    @classmethod
    def _program(cls, company):
        program = cls.env['loyalty.program'].with_company(company).create({
            'name': f'Settled Program {company.name}',
            'program_type': 'consign',
            'company_id': company.id,
            'consign_grant_rule_ids': [Command.create({
                'trigger_product_id': cls.trigger.id,
                'grant_line_ids': [Command.create({
                    'entitlement_product_id': cls.entitlement.id,
                    'product_uom_id': cls.entitlement.uom_id.id,
                    'quantity': 2,
                })],
            })],
        })
        # Afterwards: the defaults of the program type clear it during creation.
        program.communication_plan_ids = [Command.create({
            'trigger': 'create',
            'mail_template_id': cls.env.ref('woow_loyalty_consign.mail_template_consign_card').id,
        })]
        return program

    def _as(self, user, record, companies=None):
        """The record as this user sees it, with nothing left of the test's own context."""
        self.env.flush_all()
        self.env.invalidate_all()
        context = {'allowed_company_ids': (companies or user.company_id).ids}
        return self.env(user=user, su=False, context=context)[record._name].browse(record.ids)

    def _order(self, company=None, product=None):
        order = self.env['sale.order'].with_company(company or self.env.company).create({
            'partner_id': self.customer.id,
            'order_line': [Command.create({
                'product_id': (product or self.trigger).id, 'product_uom_qty': 1, 'price_unit': 100,
                'tax_id': [Command.clear()],
            })],
        })
        order.action_confirm()
        order._create_invoices().action_post()
        self.assertFalse(self._ledger(order))
        return order

    def _outstanding(self, move, data=None):
        """The open receivable line of a bank entry that settles this invoice or credit note."""
        data = data or self.company_data
        sign = 1 if move.move_type == 'out_invoice' else -1
        receivable = move.line_ids.filtered(lambda line: line.account_type == 'asset_receivable')
        entry = self.env['account.move'].with_company(move.company_id).create({
            'move_type': 'entry',
            'journal_id': data['default_journal_misc'].id,
            'line_ids': [Command.create({
                'account_id': receivable.account_id.id, 'partner_id': self.customer.id,
                'balance': -sign * move.amount_total,
            }), Command.create({
                'account_id': data['default_account_assets'].id,
                'balance': sign * move.amount_total,
            })],
        })
        entry.action_post()
        return entry.line_ids.filtered(lambda line: line.account_id == receivable.account_id)

    def _ledger(self, order):
        return self.env['loyalty.consign.movement'].sudo().search([
            ('source_model', '=', 'sale.order.line'),
            ('source_res_id', 'in', order.order_line.ids),
        ])

    def _assert_state(self, move, state):
        self.env.invalidate_all()
        self.assertEqual(move.payment_state, state)

    def test_accountant_reconciles_the_payment(self):
        order = self._order()
        invoice = order.invoice_ids
        line = self._outstanding(invoice)
        with self.assertRaises(AccessError):
            self._as(self.accountant, self.program).read(['name'])
        self._as(self.accountant, invoice).js_assign_outstanding_line(line.id)
        self._assert_state(invoice, 'paid')
        movement = self._ledger(order)
        self.assertEqual((movement.movement_type, movement.quantity), ('issue', 2))
        self.assertEqual(movement.product_id, self.entitlement)
        self.assertEqual(movement.card_id.program_id, self.program)
        self.assertEqual(movement.card_id.partner_id, self.customer)
        # The journal names the person who settled the invoice, not the system.
        for record in (movement, movement.operation_id, movement.aggregate_line_id, movement.card_id):
            with self.subTest(model=record._name):
                self.assertEqual(record.create_uid, self.accountant)
        # The customer is told, as when a salesperson registers the payment.
        self.assertTrue(self.env['mail.mail'].sudo().search_count([
            ('model', '=', 'loyalty.card'), ('res_id', '=', movement.card_id.id),
        ]))

    def test_accountant_registers_the_payment(self):
        order = self._order()
        invoice = order.invoice_ids
        accounting = self._as(self.accountant, invoice)
        accounting.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=invoice.ids,
        ).create({}).action_create_payments()
        self._assert_state(invoice, 'paid')
        self.assertEqual(self._ledger(order).quantity, 2)

    def test_accountant_opens_the_sales_order(self):
        order = self._order()
        invoice = order.invoice_ids
        # Settled by someone with sales rights: this is about opening the order only.
        invoice.js_assign_outstanding_line(self._outstanding(invoice).id)
        movement = self._ledger(order)
        self.assertEqual(movement.quantity, 2)
        names = ['consign_line_count', 'consign_source_movement_count',
                 'consign_line_ids', 'consign_source_movement_ids']
        accounting = self._as(self.accountant, order)
        self.assertEqual(accounting.read(names), [{'id': order.id} | dict(zip(names, (0, 0, [], [])))])
        self.assertEqual(Form(self._as(self.accountant, order)).consign_line_count, 0)
        # Whoever may read the ledger still gets both buttons.
        self.assertEqual(self._as(self.env.user, order).read(names), [{'id': order.id} | dict(zip(
            names, (1, 1, movement.aggregate_line_id.ids, movement.ids)))])

    def test_ordinary_invoice(self):
        """Programs are looked up for every paid invoice, so any of them used to be refused."""
        order = self._order(product=self.ordinary)
        direct = self.env['account.move'].create({
            'move_type': 'out_invoice', 'partner_id': self.customer.id,
            'invoice_date': '2026-01-01',
            'invoice_line_ids': [Command.create({
                'product_id': self.ordinary.id, 'quantity': 1, 'price_unit': 100,
                'tax_ids': [Command.clear()],
            })],
        })
        direct.action_post()
        for source, invoice in (('sale order', order.invoice_ids), ('no sale order', direct)):
            with self.subTest(source=source):
                line = self._outstanding(invoice)
                self._as(self.accountant, invoice).js_assign_outstanding_line(line.id)
                self._assert_state(invoice, 'paid')
        self.assertFalse(self._ledger(order))
        self.assertFalse(self.env['loyalty.card'].sudo().search_count([
            ('program_id', '=', self.program.id),
        ]))

    def test_unreconcile_and_reset_to_draft(self):
        """The other direction keeps what was issued, and issues nothing twice."""
        order = self._order()
        invoice = order.invoice_ids
        line = self._outstanding(invoice)
        self._as(self.accountant, invoice).js_assign_outstanding_line(line.id)
        movement = self._ledger(order)
        self.assertEqual(len(movement), 1)

        self._as(self.accountant, line).remove_move_reconcile()
        self._assert_state(invoice, 'not_paid')
        self.assertEqual(self._ledger(order), movement)
        self._as(self.accountant, invoice).js_assign_outstanding_line(line.id)
        self._assert_state(invoice, 'paid')
        self.assertEqual(self._ledger(order), movement)

        self._as(self.accountant, invoice).button_draft()
        self.env.invalidate_all()
        self.assertEqual(invoice.state, 'draft')
        self.assertEqual(self._ledger(order), movement)
        self._as(self.accountant, invoice).action_post()
        self._as(self.accountant, invoice).js_assign_outstanding_line(line.id)
        self._assert_state(invoice, 'paid')
        self.assertEqual(self._ledger(order), movement)

    def test_credit_note(self):
        order = self._order()
        invoice = order.invoice_ids
        self._as(self.accountant, invoice).js_assign_outstanding_line(self._outstanding(invoice).id)
        movement = self._ledger(order)
        self.assertEqual(len(movement), 1)

        accounting = self._as(self.accountant, invoice)
        wizard = accounting.env['account.move.reversal'].with_context(
            active_model='account.move', active_ids=invoice.ids,
        ).create({'journal_id': invoice.journal_id.id})
        wizard.reverse_moves()
        refund = self.env['account.move'].browse(wizard.new_move_ids.ids)
        self.assertEqual(refund.move_type, 'out_refund')
        self._as(self.accountant, refund).action_post()
        self._as(self.accountant, refund).js_assign_outstanding_line(self._outstanding(refund).id)
        # Odoo calls a credit note settled by a journal entry reversed, not paid.
        self._assert_state(refund, 'reversed')
        # A credit note never takes entitlements back; that is a separate command.
        self.assertEqual(self._ledger(order), movement)

    def test_companies_stay_apart(self):
        other_data = self.setup_other_company(name='Consign Second Company')
        other = other_data['company']
        other_program = self._program(other)
        order, other_order = self._order(), self._order(other)
        self.assertEqual(other_order.invoice_ids.company_id, other)
        line = self._outstanding(order.invoice_ids)
        other_line = self._outstanding(other_order.invoice_ids, other_data)

        # Rights in the first company only: the second one stays closed.
        with self.assertRaises(AccessError):
            self._as(self.accountant, other_order.invoice_ids).js_assign_outstanding_line(other_line.id)
        self._assert_state(other_order.invoice_ids, 'not_paid')
        self.assertFalse(self._ledger(other_order))

        # Rights in both, while working in the first: only the invoice's company counts.
        companies = self.env.company | other
        both = self._accountant('consign.accountant.both', companies)
        self._as(both, other_order.invoice_ids, companies).js_assign_outstanding_line(other_line.id)
        self._assert_state(other_order.invoice_ids, 'paid')
        movement = self._ledger(other_order)
        self.assertEqual((movement.company_id, movement.card_id.program_id), (other, other_program))
        cards = self.env['loyalty.card'].sudo()
        self.assertFalse(cards.search([('program_id', '=', self.program.id)]))

        self._as(both, order.invoice_ids, companies).js_assign_outstanding_line(line.id)
        movement = self._ledger(order)
        self.assertEqual((movement.company_id, movement.card_id.program_id), (self.env.company, self.program))
        self.assertEqual(cards.search_count([('program_id', '=', other_program.id)]), 1)

    def test_no_new_rights_for_the_accountant(self):
        order = self._order()
        invoice = order.invoice_ids
        self._as(self.accountant, invoice).js_assign_outstanding_line(self._outstanding(invoice).id)
        movement = self._ledger(order)
        records = (
            movement, movement.operation_id, movement.aggregate_line_id, movement.card_id,
            self.program, self.program.consign_grant_rule_ids,
            self.program.consign_grant_rule_ids.grant_line_ids,
        )
        for record in records:
            record = self._as(self.accountant, record)
            with self.subTest(model=record._name):
                with self.assertRaises(AccessError):
                    record.read(['display_name'])
                with self.assertRaises(AccessError):
                    record.search([])
                for operation in ('write', 'create', 'unlink'):
                    self.assertFalse(record.browse().has_access(operation), operation)
        card = self._as(self.accountant, movement.card_id)
        for action in ('action_open_redeem_wizard', 'action_open_adjust_wizard'):
            with self.subTest(action=action), self.assertRaises(AccessError):
                getattr(card, action)()
        # Nor can the elevated step be called from outside.
        for model, name in (
            (invoice, '_issue_consign_paid_invoice_grants'),
            (invoice, '_invoice_paid_hook'),
            (self.env['loyalty.consign.engine'], '_issue'),
        ):
            with self.subTest(method=name), self.assertRaises(AccessError):
                get_public_method(model, name)
