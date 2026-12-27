# -*- coding: utf-8 -*-

from odoo import fields, models


class AppointmentBooking(models.Model):
    """Legacy consignment fields retained only for historical audit.

    Consignment redemption is intentionally no longer part of the booking
    lifecycle. Website cart checkout is the future owner of entitlement
    selection, payment validation, and redemption creation.
    """

    _inherit = 'appointment.booking'

    consign_line_id = fields.Many2one(
        'loyalty.consign.line',
        string='Consignment Line',
        ondelete='set null',
        copy=False,
        help='Historical link left by the former booking redemption; new bookings no longer write it.',
    )
    consign_card_id = fields.Many2one(
        'loyalty.card',
        string='Consignment Card',
        related='consign_line_id.card_id',
        store=True,
    )
    consign_reserved_qty = fields.Float(
        'Reserved Quantity (legacy)',
        default=0.0,
        copy=False,
        help='Historical value reserved by former bookings; new bookings no longer reserve consignment quantities.',
    )
    consign_redemption_id = fields.Many2one(
        'loyalty.consign.redemption',
        string='Redemption Document',
        ondelete='set null',
        copy=False,
        help='Historical redemption document created by the former booking redemption; new bookings no longer create one.',
    )
    consign_enabled = fields.Boolean(
        related='appointment_type_id.consign_enabled',
    )
