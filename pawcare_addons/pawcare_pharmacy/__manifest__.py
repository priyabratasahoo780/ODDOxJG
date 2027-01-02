# -*- coding: utf-8 -*-
{
    'name': 'PawCare Pharmacy & Inventory',
    'version': '19.0.1.0.0',
    'category': 'Healthcare/Veterinary',
    'summary': 'Pharmacy products, lot expiry blocking, low-stock & expiry alerts integrated with Odoo Inventory',
    'author': 'PashuMitra Pet Care / ODDOxJG',
    'license': 'LGPL-3',
    'depends': ['pawcare_core', 'stock', 'product_expiry', 'purchase', 'sale_stock'],
    'data': [
        'security/ir.model.access.csv',
        'data/pawcare_pharmacy_data.xml',
        'views/pawcare_pharmacy_views.xml',
    ],
    'demo': [
        'demo/pawcare_pharmacy_demo.xml',
    ],
    'installable': True,
    'application': False,
}
