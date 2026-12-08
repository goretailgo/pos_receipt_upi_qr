# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

MAX_UPI_ACCOUNTS = 5


class PosUpiAccount(models.Model):
    _name = 'pos.upi.account'
    _description = 'POS UPI Account (rotation)'
    _order = 'config_id, sequence, id'

    config_id = fields.Many2one('pos.config', string='Point of Sale', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='config_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Label', required=True, help='Short name shown in POS, e.g. "UPI 1 - Owner PhonePe"')
    upi_id = fields.Char(string='UPI ID', required=True, help='e.g. 9XXXXXXXXX@ybl')
    merchant_name = fields.Char(string='Merchant Name', help='Leave empty to use the POS merchant name')
    limit_amount = fields.Float(string='Limit', help='Max amount this UPI may accept per limit period. 0 = no limit.')
    active = fields.Boolean(default=True)
    log_ids = fields.One2many('pos.upi.log', 'account_id', string='Logs')
    used_amount = fields.Float(string='Used', help='Amount accepted in the current limit period', compute='_compute_usage')
    usage_percent = fields.Float(string='Usage %', compute='_compute_usage')
    is_current = fields.Boolean(string='Active QR', compute='_compute_usage')

    @api.depends('limit_amount', 'config_id.upi_current_account_id')
    def _compute_usage(self):
        for acc in self:
            real = acc._origin  # the Settings form works on in-memory copies of the lines
            cfg = real.config_id
            used = cfg._grg_upi_used_amounts().get(real.id, 0.0) if real.id and cfg else 0.0
            acc.used_amount = used
            acc.usage_percent = (used / acc.limit_amount * 100.0) if acc.limit_amount else 0.0
            acc.is_current = bool(real.id) and cfg.upi_current_account_id.id == real.id

    @api.depends('name', 'upi_id')
    def _compute_display_name(self):
        for acc in self:
            acc.display_name = f"{acc.name or ''} ({acc.upi_id or ''})"

    @api.constrains('config_id', 'active')
    def _check_max_accounts(self):
        for config in self.mapped('config_id'):
            count = self.with_context(active_test=True).search_count([('config_id', '=', config.id)])
            if count > MAX_UPI_ACCOUNTS:
                raise ValidationError(_("You can configure a maximum of %s active UPI numbers per Point of Sale.", MAX_UPI_ACCOUNTS))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('upi_id'):
                vals['upi_id'] = vals['upi_id'].strip()
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('upi_id'):
            vals['upi_id'] = vals['upi_id'].strip()
        return super().write(vals)

    @api.constrains('upi_id', 'config_id')
    def _check_unique_upi_id(self):
        for acc in self:
            upi = (acc.upi_id or '').strip().lower()
            if not upi:
                continue
            others = self.with_context(active_test=False).search(
                [('config_id', '=', acc.config_id.id), ('id', '!=', acc.id)])
            if others.filtered(lambda o: (o.upi_id or '').strip().lower() == upi):
                raise ValidationError(_("UPI ID '%s' is already added for this Point of Sale. Each UPI number must be different.", acc.upi_id))

    @api.constrains('limit_amount')
    def _check_limit(self):
        for acc in self:
            if acc.limit_amount < 0:
                raise ValidationError(_("UPI acceptance limit cannot be negative."))
