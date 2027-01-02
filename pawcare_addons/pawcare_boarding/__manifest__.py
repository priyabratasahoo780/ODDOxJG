# -*- coding: utf-8 -*-
{
    'name': 'PawCare Boarding & Kennels',
    'version': '19.0.1.0.0',
    'category': 'Healthcare/Veterinary',
    'summary': 'Kennel management (8 dog + 4 cat), overlap prevention, 50% advance billing & daily care logs',
    'author': 'PashuMitra Pet Care / ODDOxJG',
    'license': 'LGPL-3',
    'depends': ['pawcare_core'],
    'data': [
        'security/ir.model.access.csv',
        'security/pawcare_boarding_rules.xml',
        'data/pawcare_boarding_data.xml',
        'views/pawcare_boarding_views.xml',
    ],
    'demo': [
        'demo/pawcare_boarding_demo.xml',
    ],
    'installable': True,
    'application': False,
}
