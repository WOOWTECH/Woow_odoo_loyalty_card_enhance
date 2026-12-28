from odoo import models


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    @classmethod
    def _get_translation_frontend_modules_name(cls):
        # The cart script uses _t(); website pages only load the terms of the modules listed here.
        return super()._get_translation_frontend_modules_name() + ['woow_loyalty_consign_website_sale']
