{
    'name': 'Member Center - Membership',
    'version': '18.0.1.0.2',
    'category': 'Sales/Loyalty',
    'summary': 'Membership status and plans in the Member Center',
    'author': 'WoowTech',
    'website': 'https://www.woowtech.com',
    'depends': [
        'woow_member_center',
        'membership',
    ],
    'data': [
        'security/ir.model.access.csv',
        'security/portal_security.xml',
        'views/portal_templates.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
    'license': 'LGPL-3',
}
