# -*- coding: utf-8 -*-

from odoo import fields, models


class AppointmentType(models.Model):
    """Legacy booking-side consignment configuration.

    These fields remain so existing records can be read during the transition.
    They no longer affect booking creation, confirmation, cancellation, or
    payment configuration. Future consignment redemption belongs to website
    cart checkout.
    """

    _inherit = 'appointment.type'

    consign_enabled = fields.Boolean(
        'Enable Consignment Redemption',
        help='Former booking redemption setting; no longer used. Redeem in the website cart instead.',
    )
    consign_program_id = fields.Many2one(
        'loyalty.program',
        string='Consignment Program',
        domain=[('program_type', '=', 'consign'), ('active', '=', True)],
    )
    consign_product_id = fields.Many2one(
        'product.product',
        string='Redeemed Item',
    )
    consign_qty = fields.Float(
        'Quantity Redeemed per Booking',
        default=1.0,
        help='Quantity redeemed by former bookings; new bookings no longer use it.',
    )
