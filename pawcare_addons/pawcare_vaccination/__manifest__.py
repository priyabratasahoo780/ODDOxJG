# -*- coding: utf-8 -*-
{
    'name': 'PawCare Vaccinations',
    'version': '19.0.1.0.0',
    'category': 'Healthcare/Veterinary',
    'summary': 'Vaccination records, configurable schedules, batch expiry link & automated reminders',
    'author': 'PashuMitra Pet Care / ODDOxJG',
    'license': 'LGPL-3',
    'depends': ['pawcare_core', 'stock', 'product_expiry'],
    'data': [
        'security/ir.model.access.csv',
        'security/pawcare_vaccination_rules.xml',
        'data/pawcare_vaccination_data.xml',
        'report/vaccination_certificate_report.xml',
        'views/pawcare_vaccination_views.xml',
    ],
    'demo': [
        'demo/pawcare_vaccination_demo.xml',
    ],
    'installable': True,
    'application': False,
}
