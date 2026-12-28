# -*- coding: utf-8 -*-

from odoo import fields, models


class LoyaltyConsignLine(models.Model):
    """Legacy reservation values retained only as historical audit data.

    Appointment bookings no longer write ``reserved_qty``. Core
    ``qty_available`` is authoritative and this bridge never overrides or
    subtracts from it.
    """

    _inherit = 'loyalty.consign.line'

    reserved_qty = fields.Float(
        'Reserved Quantity',
        default=0.0,
        help='Historical value reserved by former bookings; it is no longer deducted from the available balance.',
    )
