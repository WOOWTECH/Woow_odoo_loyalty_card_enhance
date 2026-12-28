{
    'name': 'Consignment Booking Bridge',
    'version': '18.0.2.0.3',
    'category': 'Sales/Loyalty',
    'summary': 'Compatibility layer for consignment redemption from former bookings; new redemptions are made in the website cart',
    'author': 'Woow Tech',
    'website': 'https://www.woow.tw',
    'license': 'LGPL-3',
    'depends': [
        'reservation_module',
        'woow_loyalty_consign',
    ],
    'data': [
        'views/appointment_type_views.xml',
        'views/appointment_booking_views.xml',
        'views/portal_templates.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
