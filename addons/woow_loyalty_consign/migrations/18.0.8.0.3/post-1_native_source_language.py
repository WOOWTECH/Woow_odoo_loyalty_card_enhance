"""Keep the texts of seeded records while the source language becomes English.

The former Chinese source texts are in i18n/zh_TW.po. Two seeded records are
noupdate, so the module update does not rewrite them:

* Where zh_TW is active but has no value of its own yet, the shown text (the
  en_US value) is stored as the zh_TW value first. Otherwise the translation
  import would replace a text the site owner edited with the seeded one.
* The untouched seeded product name then gets its English source name.

The deposit notification is content a site owner edits: the texts shown so far,
including the message body, stay the zh_TW texts, and its language expression is
left alone.

Two different releases were numbered 18.0.8.0.1, one of them without this step.
It therefore runs in 18.0.8.0.3 for every site; where it already ran, zh_TW has
a value and nothing changes.
"""

import logging


_logger = logging.getLogger(__name__)

# The POS module already seeded this name; its Chinese comes from zh_TW.po.
SEEDED_ENGLISH_NAME = 'Consignment Redemption'

# (table, translated columns, xml id, query of the record id for that xml id)
SEEDED = [
    (
        'product_template', ('name',), 'consign_redemption_product',
        """SELECT product.product_tmpl_id
             FROM product_product product
             JOIN ir_model_data data
               ON data.model = 'product.product' AND data.res_id = product.id
            WHERE data.module = 'woow_loyalty_consign' AND data.name = %s""",
    ),
    (
        'mail_template', ('name', 'subject', 'body_html'),
        'mail_template_consign_card',
        """SELECT data.res_id
             FROM ir_model_data data
            WHERE data.model = 'mail.template'
              AND data.module = 'woow_loyalty_consign' AND data.name = %s""",
    ),
]


def migrate(cr, version):
    if not version:
        return
    cr.execute("SELECT 1 FROM res_lang WHERE code = 'zh_TW' AND active")
    if cr.fetchone():
        for table, columns, name, record_query in SEEDED:
            for column in columns:
                cr.execute(
                    f"""UPDATE {table}
                           SET {column} = {column}
                               || jsonb_build_object('zh_TW', {column}->>'en_US')
                         WHERE id IN ({record_query})
                           AND {column}->>'en_US' <> %s
                           AND {column}->>'zh_TW' IS NULL""",
                    (name, SEEDED_ENGLISH_NAME),
                )
    table, _columns, name, record_query = SEEDED[0]
    cr.execute(
        f"""UPDATE {table}
               SET name = name || jsonb_build_object('en_US', %s::text)
             WHERE name->>'en_US' = %s AND id IN ({record_query})""",
        (SEEDED_ENGLISH_NAME, '寄品核銷', name),
    )
    if cr.rowcount:
        _logger.info('The seeded redemption product now has an English source name')
