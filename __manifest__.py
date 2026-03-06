# -*- coding: utf-8 -*-
{
    'name': 'POS Receipt UPI QR Code',
    'version': '1.0.0',
    'category': 'Point of Sale',
    'summary': 'Add UPI QR Code to POS Receipt for direct payment scanning',
    'author': 'Khatri Designer',
    'depends': ['point_of_sale'],
    'data': [
        'views/res_config_settings_views.xml',
    ],
    'assets': {
        'point_of_sale._assets_pos': [
            'pos_receipt_qr/static/src/js/qrious.min.js',
            'pos_receipt_qr/static/src/js/receipt_qr.js',
            'pos_receipt_qr/static/src/xml/receipt_qr.xml',
        ],
    },
    'installable': True,
    'auto_install': False,
    'license': 'LGPL-3',
}
