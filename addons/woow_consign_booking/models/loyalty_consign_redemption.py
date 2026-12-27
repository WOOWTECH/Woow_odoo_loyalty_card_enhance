# -*- coding: utf-8 -*-
from odoo import fields, models


class LoyaltyConsignRedemption(models.Model):
    _inherit = 'loyalty.consign.redemption'

    booking_id = fields.Many2one(
        'appointment.booking',
        string='Related Booking',
        ondelete='set null',
        help='The booking this document was created from by the booking redemption',
    )
