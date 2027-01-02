# -*- coding: utf-8 -*-
{
    'name': 'PawCare Grooming',
    'version': '19.0.1.0.0',
    'category': 'Healthcare/Veterinary',
    'summary': 'Grooming bookings, senior groomer rules, checklist & before/after photos',
    'author': 'PashuMitra Pet Care / ODDOxJG',
    'license': 'LGPL-3',
    'depends': ['pawcare_core', 'pawcare_appointment'],
    'data': [
        'security/ir.model.access.csv',
        'data/pawcare_grooming_data.xml',
        'views/pawcare_grooming_views.xml',
    ],
    'demo': [
        'demo/pawcare_grooming_demo.xml',
    ],
    'installable': True,
    'application': False,
}
