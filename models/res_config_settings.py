# -*- coding: utf-8 -*-
from odoo import fields, models

class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    pos_upi_id = fields.Char(
        related='pos_config_id.upi_id',
        readonly=False,
        string='UPI ID',
    )
    pos_upi_merchant_name = fields.Char(
        related='pos_config_id.upi_merchant_name',
        readonly=False,
        string='UPI Merchant Name',
    )
    pos_show_upi_qr = fields.Boolean(
        related='pos_config_id.show_upi_qr',
        readonly=False,
        string='Show UPI QR Code on Receipt',
    )

    # ---- Multi-UPI rotation ----
    pos_upi_multi_enabled = fields.Boolean(
        related='pos_config_id.upi_multi_enabled', readonly=False,
    )
    pos_upi_account_ids = fields.One2many(
        related='pos_config_id.upi_account_ids', readonly=False,
    )
    pos_upi_limit_period = fields.Selection(
        related='pos_config_id.upi_limit_period', readonly=False,
    )
    pos_upi_alert_percent = fields.Integer(
        related='pos_config_id.upi_alert_percent', readonly=False,
    )
    pos_upi_count_method_ids = fields.Many2many(
        related='pos_config_id.upi_count_method_ids', readonly=False,
    )

    def action_grg_upi_reset_usage(self):
        self.ensure_one()
        self.pos_config_id.action_grg_upi_reset_usage()
        return True

    def action_grg_upi_open_logs(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('pos_receipt_qr.action_pos_upi_log')
        action['domain'] = [('config_id', '=', self.pos_config_id.id)]
        return action
