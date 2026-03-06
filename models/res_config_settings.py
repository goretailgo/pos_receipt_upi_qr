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
