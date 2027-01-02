# -*- coding: utf-8 -*-
{
    'name': 'PawCare Role-Based Authentication',
    'version': '19.0.1.0.0',
    'category': 'Healthcare/Veterinary',
    'summary': 'Split-screen orange-peach Login & Pet Parent Sign Up with server-side RBAC redirects, reset & email verification',
    'author': 'PashuMitra Pet Care / ODDOxJG',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'web',
        'mail',
        'auth_signup',
        'portal',
        'pawcare_core',
        'pawcare_dashboard',
        'pawcare_portal',
    ],
    'data': [
        'security/ir.model.access.csv',
        'views/auth_templates.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'pawcare_auth/static/src/scss/pawcare_auth.scss',
        ],
    },
    'installable': True,
    'application': False,
}
