# -*- coding: utf-8 -*-
{

    'name': "QuickBooks Odoo Connector",

    'summary': """
        Quickbooks Odoo Connector supports two-way synchronization which makes management a lot more easier!
        Our module helps you integrate and manage your Quickbooks Online with Odoo.
        Sync Quickbooks and Odoo with just one click.""",

    'description': """
        - Export and Import data to and from Quickbooks Online.
        - For enabling Chart Of Accounts, activate accounting features by enabling the option in user settings.
    """,

    'author': "Techspawn Solutions Pvt Ltd",
    'website': "http://www.techspawn.com",

    # Categories can be used to filter modules in modules listing
    # Check https://github.com/odoo/odoo/blob/master/openerp/addons/base/module/module_data.xml
    # for the full list
    'license':'OPL-1',
    'category': 'Accounting',
    'version': '18.0.2.0.0',
    # live url -> demo
    'live_test_url': 'https://techspawn.com/odoo-demo/',
    # any module necessary for this one to work correctly
    'depends': ['base', 'sale', 'sale_management', 'stock', 'purchase', 'hr'],
     'price': 350.00,
    'currency': 'USD',

    # always loaded
    'data': [
        'data/data.xml',
        'security/ir.model.access.csv',
        'views/message_wizard.xml',
        'views/backend.xml',
        'views/product_quick.xml',
        'views/quick_account.xml',
    ],
    'external_dependencies': {
        'python': ['requests_oauthlib'],
    },

    "images": ['static/description/qb_v18.gif'],
    'installable': True,
    'application': True,
}
