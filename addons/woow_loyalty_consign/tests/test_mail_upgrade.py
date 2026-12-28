"""A tenant's noupdate deposit mail must survive a safe module upgrade."""

import importlib.util
from pathlib import Path

from lxml import etree
from psycopg2.extras import Json

from odoo.tests.common import TransactionCase
from odoo.tools.translate import TranslationImporter


MIGRATIONS = Path(__file__).resolve().parents[1] / 'migrations' / '18.0.8.0.3'
STEPS = ('post-1_native_source_language.py', 'post-2_repair_legacy_deposit_mail.py')


def _load(name):
    spec = importlib.util.spec_from_file_location('consign_mail_upgrade', MIGRATIONS / name)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


def _legacy_body(heading, note):
    return f'''<div><p>{note}</p><table><thead><tr>
        <th>{heading}</th><th>Remaining</th><th>Expiry</th>
        </tr></thead><tbody>
        <t t-foreach="object.consign_line_ids.filtered(lambda l: l.state != 'cancelled')" t-as="line">
        <tr><td><t t-out="line.product_desc"/></td>
        <td><t t-out="line.qty_remaining"/></td>
        <td><t t-if="line.x_expiry_date"><t t-out="line.x_expiry_date"/></t></td>
        </tr></t></tbody></table></div>'''


class TestConsignMailUpgrade(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['res.lang']._activate_lang('zh_TW')
        cls.template = cls.env.ref('woow_loyalty_consign.mail_template_consign_card')

    def _store(self, **columns):
        self.env.flush_all()
        for column, values in columns.items():
            self.env.cr.execute(
                f'UPDATE mail_template SET {column} = %s WHERE id = %s',
                (Json(values), self.template.id),
            )
        self.env.invalidate_all()

    def _stored(self, column='body_html'):
        self.env.cr.execute(
            f'SELECT {column} FROM mail_template WHERE id = %s', (self.template.id,))
        return self.env.cr.fetchone()[0]

    def _upgrade(self, version):
        """Run both steps, then load the translations as a module update does."""
        for name in STEPS:
            _load(name).migrate(self.env.cr, version)
        importer = TranslationImporter(self.env.cr, verbose=False)
        importer.load_file('woow_loyalty_consign/i18n/zh_TW.po', 'zh_TW')
        importer.save(overwrite=True)
        self.env.invalidate_all()

    def test_legacy_expiry_column_is_removed_without_losing_other_columns(self):
        migration = _load(STEPS[1])
        repaired = migration._repair_legacy_body(_legacy_body('Item', 'Hello'))
        root = etree.fromstring(repaired.encode())
        self.assertEqual(len(root.xpath('.//th')), 2)
        self.assertEqual(len(root.xpath('.//td')), 2)
        self.assertIn('object._consign_recipient_balance_lines()', repaired)
        self.assertIn('line.qty_available', repaired)
        self.assertNotIn('x_expiry_date', repaired)
        self.assertEqual(migration._repair_legacy_body(repaired), repaired)
        first_release = _legacy_body('Item', 'Hello').replace('x_expiry_date', 'date_expiry')
        self.assertEqual(migration._repair_legacy_body(first_release), repaired)

    def test_body_edited_in_the_web_editor_is_repaired(self):
        migration = _load(STEPS[1])
        body = f'<p>Shop&nbsp;A &amp; B<br/></p>{_legacy_body("Item", "Hi")}<p>Bye</p>'
        repaired = migration._repair_legacy_body(body)
        self.assertNotIn('x_expiry_date', repaired)
        self.assertTrue(repaired.startswith('<p>Shop&nbsp;A &amp; B<br/></p><div>'))
        self.assertTrue(repaired.endswith('</div><p>Bye</p>'))

    def test_every_language_is_repaired_and_keeps_the_owner_text(self):
        for version in ('18.0.8.0.0', '18.0.8.0.1', '18.0.8.0.2'):
            with self.subTest(version=version):
                self._store(body_html={
                    'en_US': _legacy_body('Item', 'OWNER EN'),
                    'zh_TW': _legacy_body('品項', '本店自訂說明'),
                })
                self._upgrade(version)
                stored = self._stored()
                self.assertIn('OWNER EN', stored['en_US'])
                self.assertIn('本店自訂說明', stored['zh_TW'])
                self.assertIn('品項', stored['zh_TW'])
                for body in stored.values():
                    self.assertNotIn('x_expiry_date', body)
                    self.assertEqual(body.count('<th>'), 2)
                self._upgrade(version)
                self.assertEqual(self._stored(), stored, 'a second run changes nothing')

    def test_texts_edited_before_the_source_was_english_stay_the_chinese_texts(self):
        self._store(
            name={'en_US': '本店通知'}, subject={'en_US': '本店主旨 {{ object.code }}'},
            body_html={'en_US': _legacy_body('品項', '本店自訂說明')},
        )
        self._upgrade('18.0.8.0.0')
        self.assertEqual(self._stored('name')['zh_TW'], '本店通知')
        self.assertEqual(self._stored('subject')['zh_TW'], '本店主旨 {{ object.code }}')
        body = self._stored()
        self.assertIn('本店自訂說明', body['zh_TW'])
        self.assertEqual(body['zh_TW'], body['en_US'])
        self.assertNotIn('x_expiry_date', body['zh_TW'])

    def test_current_template_is_left_alone(self):
        columns = ('name', 'subject', 'body_html')
        self._store(**{
            column: {'en_US': self._stored(column)['en_US'], 'zh_TW': f'中文 {column}'}
            for column in columns
        })
        before = [self._stored(column) for column in columns]
        self._upgrade('18.0.8.0.1')
        self.assertEqual([self._stored(column) for column in columns], before)
