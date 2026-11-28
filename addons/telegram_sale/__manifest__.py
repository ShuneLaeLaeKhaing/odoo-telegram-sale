{
    'name': 'Telegram Sale Quotation',
    'version': '19.0.1.0.0',
    'category': 'Sales',
    'summary': 'Create draft sale quotations from Telegram and expose order totals',
    'author': 'Custom',
    'depends': ['sale'],
    'data': [
        'data/telegram_data.xml',
        'views/sale_order_views.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
