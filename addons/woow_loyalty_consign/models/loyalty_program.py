from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class LoyaltyProgram(models.Model):
    _inherit = 'loyalty.program'

    program_type = fields.Selection(
        selection_add=[('consign', 'Consignment Card')],
        ondelete={'consign': 'set default'},
    )
    consign_card_count = fields.Integer(
        string='Consignment Card Count', compute='_compute_consign_card_count',
    )
    consign_grant_rule_ids = fields.One2many(
        'loyalty.consign.grant.rule',
        'program_id',
        string='Consignment Grant Rules',
        copy=True,
    )
    consign_trigger_product_ids = fields.Many2many(
        'product.product',
        string='Consignment Trigger Products',
        compute='_compute_consign_trigger_product_ids',
    )

    @api.depends('consign_grant_rule_ids.trigger_product_id')
    def _compute_consign_trigger_product_ids(self):
        for program in self:
            program.consign_trigger_product_ids = (
                program.consign_grant_rule_ids.mapped('trigger_product_id')
            )

    @api.constrains('program_type', 'active', 'company_id', 'consign_grant_rule_ids')
    def _check_consign_grant_rules(self):
        for program in self:
            if program.consign_grant_rule_ids and program.program_type != 'consign':
                raise ValidationError(_('Only consignment programs can have consignment grant rules.'))
            if program.active:
                program.consign_grant_rule_ids._check_active_trigger_overlap()

    @api.constrains('reward_ids')
    def _constrains_reward_ids(self):
        """Consignment programs grant items, so they are the only ones without a reward."""
        others = self.filtered(lambda program: program.program_type != 'consign')
        super(LoyaltyProgram, others)._constrains_reward_ids()

    def _compute_consign_card_count(self):
        for program in self:
            if program.program_type == 'consign':
                program.consign_card_count = self.env['loyalty.card'].sudo().search_count([
                    ('program_id', '=', program.id),
                ])
            else:
                program.consign_card_count = 0

    def action_view_consign_cards(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Consignment Cards'),
            'res_model': 'loyalty.card',
            'view_mode': 'list,form',
            'domain': [('program_id', '=', self.id)],
        }

    @api.depends('program_type')
    def _compute_is_nominative(self):
        super()._compute_is_nominative()
        for program in self:
            if program.program_type == 'consign':
                program.is_nominative = True

    @api.depends('program_type')
    def _compute_is_payment_program(self):
        super()._compute_is_payment_program()
        for program in self:
            if program.program_type == 'consign':
                program.is_payment_program = False

    def _inverse_mail_template_id(self):
        """Odoo keeps the template picked on the form for gift cards and eWallets only."""
        super()._inverse_mail_template_id()
        for program in self.filtered(lambda item: item.program_type == 'consign'):
            template = program.mail_template_id
            plans = program.communication_plan_ids
            if not template:
                plans.unlink()
            elif plans:
                plans.write({'trigger': 'create', 'mail_template_id': template.id})
            else:
                plans.create({
                    'program_id': program.id,
                    'trigger': 'create',
                    'mail_template_id': template.id,
                })

    def _program_type_default_values(self):
        res = super()._program_type_default_values()
        res['consign'] = {
            'applies_on': 'future',
            'trigger': 'auto',
            'portal_visible': True,
            'portal_point_name': _('Items'),
            'is_nominative': True,
            'rule_ids': [(5, 0, 0)],
            'reward_ids': [(5, 0, 0)],
            'communication_plan_ids': [(5, 0, 0)],
        }
        return res

    def _program_items_name(self):
        res = super()._program_items_name()
        res['consign'] = _('Consignment Cards')
        return res

    @api.onchange('program_type')
    def _onchange_program_type_consign(self):
        if self.program_type == 'consign':
            if not self.mail_template_id:
                template = self.env.ref(
                    'woow_loyalty_consign.mail_template_consign_card',
                    raise_if_not_found=False,
                )
                self.mail_template_id = template
