{
    'name': 'Loyalty Member Center',
    'version': '18.0.2.0.3',
    'category': 'Sales/Loyalty',
    'summary': 'Member Center portal hub: modular, install only the features you need',
    'description': """
        Member Center portal hub
        ========================
        One Member Center page for the portal; the feature modules add their cards to it by xpath:

        Modules that go with it:
        - woow_mc_ewallet: eWallet
        - woow_mc_loyalty: loyalty cards
        - woow_mc_gift_card: gift cards
        - woow_mc_coupon: coupons
        - woow_mc_consign: consignment cards
        - woow_mc_membership: membership
    """,
    'author': 'WoowTech',
    'website': 'https://www.woowtech.com',
    'depends': [
        'portal',
        'loyalty',
    ],
    'data': [
        'security/ir.model.access.csv',
        'security/portal_security.xml',
        'views/portal_templates.xml',
        'views/loyalty_history_snippet.xml',
        'views/loyalty_history_page.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'woow_member_center/static/src/css/member_center.css',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
    'auto_install': False,
    'license': 'LGPL-3',
}
