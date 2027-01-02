# -*- coding: utf-8 -*-
{
    'name': 'PawCare Appointments',
    'version': '19.0.1.0.0',
    'category': 'Healthcare/Veterinary',
    'summary': 'Intelligent appointment scheduling with staff & room conflict prevention',
    'author': 'PashuMitra Pet Care / ODDOxJG',
    'license': 'LGPL-3',
    'depends': ['pawcare_core', 'calendar'],
    'data': [
        'security/ir.model.access.csv',
        'security/pawcare_appointment_rules.xml',
        'data/pawcare_appointment_data.xml',
        'views/pawcare_appointment_views.xml',
    ],
    'demo': [
        'demo/pawcare_appointment_demo.xml',
    ],
    'installable': True,
    'application': False,
}
