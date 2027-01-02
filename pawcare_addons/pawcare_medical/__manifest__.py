# -*- coding: utf-8 -*-
{
    'name': 'PawCare Veterinary Medical',
    'version': '19.0.1.0.0',
    'category': 'Healthcare/Veterinary',
    'summary': 'Veterinary consultations, clinical observations, prescriptions & weight tracking',
    'author': 'PashuMitra Pet Care / ODDOxJG',
    'license': 'LGPL-3',
    'depends': ['pawcare_core', 'pawcare_appointment'],
    'data': [
        'security/ir.model.access.csv',
        'security/pawcare_medical_rules.xml',
        'data/pawcare_medical_data.xml',
        'report/consultation_report.xml',
        'views/pawcare_medical_views.xml',
    ],
    'demo': [
        'demo/pawcare_medical_demo.xml',
    ],
    'installable': True,
    'application': False,
}
