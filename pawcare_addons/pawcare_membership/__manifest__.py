# -*- coding: utf-8 -*-
{
    'name': 'PawCare Memberships & Packages',
    'version': '19.0.1.0.0',
    'category': 'Healthcare/Veterinary',
    'summary': 'Puppy Starter Pack, Annual Wellness Plan, benefit tracking & auto pharmacy discount',
    'author': 'PashuMitra Pet Care / ODDOxJG',
    'license': 'LGPL-3',
    'depends': ['pawcare_core', 'pawcare_pharmacy'],
    'data': [
        'security/ir.model.access.csv',
        'data/pawcare_membership_data.xml',
        'views/pawcare_membership_views.xml',
    ],
    'demo': [
        'demo/pawcare_membership_demo.xml',
    ],
    'installable': True,
    'application': False,
}
