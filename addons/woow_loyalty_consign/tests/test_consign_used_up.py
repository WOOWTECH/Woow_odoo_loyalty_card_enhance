"""A float residue below half the unit rounding counts as used up."""

import importlib.util
from pathlib import Path

from odoo.tests.common import TransactionCase


MIGRATION = (
    Path(__file__).resolve().parents[1] / 'migrations' / '18.0.8.0.4' / 'post-migration.py'
)


class TestConsignUsedUp(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({
            'name': 'Used Up Customer', 'company_id': cls.env.company.id,
        })
        cls.program = cls.env['loyalty.program'].create({
            'name': 'Used Up Program', 'program_type': 'consign',
            'company_id': cls.env.company.id,
            'currency_id': cls.env.company.currency_id.id,
        })
        cls.engine = cls.env['loyalty.consign.engine'].with_context(loyalty_no_mail=True)

    def _issue(self, name, quantity):
        product = self.env['product.product'].create({
            'name': name, 'type': 'service', 'list_price': 100,
        })
        card = self.engine._issue(
            source=self.partner, partner=self.partner, program=self.program,
            grants=[{'product': product, 'quantity': quantity}],
            idempotency_key=f'used-up-{name}',
        ).movement_ids.card_id
        return card.consign_line_ids.filtered(lambda line: line.product_id == product)

    def _redeem(self, line, quantity):
        key = f'used-up-{line.id}-{quantity}'
        hold = self.engine._authorize(self.partner, self.partner, [{
            'card_id': line.card_id.id, 'product_id': line.product_id.id,
            'quantity': quantity,
        }], key).hold_ids
        return self.engine._capture(
            self.partner, self.partner, hold, f'{key}-capture',
        ).movement_ids

    def _used_up(self, name='Used Up'):
        line = self._issue(name, 0.8)
        self._redeem(line, 0.1)
        return line, self._redeem(line, 0.7)

    def _cancelled(self):
        line = self._issue('Cancelled', 0.8)
        self._redeem(line, 0.1)
        line.action_cancel()
        return line

    def assertResidue(self, line):
        """The premise of these tests: not zero, yet nothing is left."""
        self.assertGreater(line.qty_remaining, 0)
        self.assertLess(line.qty_remaining, 1e-9)

    def test_residue_is_used_up(self):
        line, _last = self._used_up()
        self.assertResidue(line)
        self.assertEqual(line.state, 'depleted')
        self.assertEqual(line.card_id.consign_active_lines, 0)
        self.assertTrue(line._assert_projection_consistent())

        cancelled = self._cancelled()
        self.assertResidue(cancelled)
        self.assertEqual(cancelled.state, 'cancelled')
        self.assertTrue(cancelled.is_cancelled)

    def test_smallest_real_quantity_stays_active(self):
        line = self._issue('Almost Used Up', 0.8)
        self._redeem(line, 0.79)
        self.assertAlmostEqual(line.qty_remaining, 0.01)
        self.assertEqual(line.state, 'active')

    def test_reversal_makes_the_line_active_again(self):
        line, last = self._used_up()
        self.engine._reverse_redeem(self.partner, self.partner, last, 0.7, 'used-up-back')
        self.assertEqual(line.state, 'active')
        self.assertAlmostEqual(line.qty_available, 0.7)

    def _migrate(self, version='18.0.8.0.3'):
        spec = importlib.util.spec_from_file_location('consign_used_up', MIGRATION)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        self.env.flush_all()
        migration.migrate(self.env.cr, version)
        self.env.invalidate_all()

    def _table(self, records):
        """Every stored column, so nothing but the expected ones may change."""
        self.env.flush_all()
        self.env.cr.execute(
            f'SELECT * FROM {records._table} WHERE id = ANY(%s) ORDER BY id', (records.ids,),
        )
        return self.env.cr.dictfetchall()

    def test_migration_corrects_only_the_state(self):
        used_up, _last = self._used_up()
        cancelled = self._cancelled()
        almost = self._issue('Almost Used Up', 0.8)
        self._redeem(almost, 0.79)
        untouched = self._issue('Untouched', 5)
        lines = used_up | cancelled | almost | untouched
        card = lines.card_id
        self.assertEqual(len(card), 1)
        corrected = (self._table(lines), self._table(card))
        movements = self._table(lines.movement_ids)

        # As the previous version stored it.
        self.env.cr.execute(
            "UPDATE loyalty_consign_line SET state = 'active', is_cancelled = false"
            " WHERE id = ANY(%s)", ((used_up | cancelled).ids,),
        )
        self.env.cr.execute(
            'UPDATE loyalty_card SET consign_active_lines = 4 WHERE id = %s', (card.id,),
        )
        self.env.invalidate_all()

        self._migrate(version=None)
        self.assertEqual(used_up.state, 'active')
        for _run in range(2):
            self._migrate()
            self.assertEqual(
                [line.state for line in (used_up, cancelled, almost, untouched)],
                ['depleted', 'cancelled', 'active', 'active'],
            )
            self.assertEqual((self._table(lines), self._table(card)), corrected)
            self.assertEqual(card.consign_active_lines, 2)
            self.assertEqual(self._table(lines.movement_ids), movements)
        self.assertTrue(lines._assert_projection_consistent())
