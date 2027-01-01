{
    'name': 'Loyalty Consignment Cards',
    'version': '18.0.8.0.7',
    'category': 'Sales/Loyalty',
    'summary': 'Adds consignment cards to Loyalty: wine cellar storage, prepaid treatments and more',
    'description': """
Consignment Card
================

Adds a consignment card type to Odoo's native Loyalty app.

**Main features:**

* Customers leave purchased goods or services with the shop and get an electronic card notification automatically
* Staff redeem by scanning the card or searching for it, and the balance is reduced accordingly
* Works for several kinds of business:
  - Wine cellar storage: bought by the case and collected bottle by bottle, with lot number and storage location
  - Medical and beauty treatments: prepaid sessions or doses used over several visits, with practitioner and dosage

**Technical features:**

* Extends loyalty.card and reuses its barcode scanning and e-mail notification
* Separate redemption documents keep a complete record of every use
* Members check their consignment balance in the portal
* The consignment card is only created once the customer invoice has been paid
    """,
    'author': 'Woow Tech',
    'website': 'https://www.woow.tw',
    'license': 'LGPL-3',
    'depends': [
        'loyalty',
        'sale_loyalty',
        'stock',
        'account',
        'mail',
    ],
    'data': [
        # Security
        'security/consign_security.xml',
        'security/ir.model.access.csv',
        'security/portal_security.xml',
        # Data
        'data/sequence_data.xml',
        'data/mail_template_data.xml',
        'data/consign_product_data.xml',
        'data/consign_hold_cron.xml',
        # Views
        'views/loyalty_program_views.xml',
        'views/loyalty_card_consign_views.xml',
        'views/loyalty_consign_line_views.xml',
        'views/loyalty_consign_movement_views.xml',
        'views/loyalty_consign_redemption_views.xml',
        'views/sale_order_views.xml',
        'views/res_partner_views.xml',
        'views/menu_views.xml',
        # Wizard
        'wizard/consign_redeem_wizard_views.xml',
        'wizard/consign_adjust_wizard_views.xml',
        # Report
        'report/consign_card_report_templates.xml',
        'report/consign_card_report_actions.xml',
    ],
    'assets': {},
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'application': False,
    'auto_install': False,
}
