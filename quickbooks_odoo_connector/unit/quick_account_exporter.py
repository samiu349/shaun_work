import logging
from .backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QboAccountExport(QuickExportAdapter):
    """Models for QBO Account export"""

    ACCOUNT_TYPE_MAP = {
        'asset_cash': ('Bank', 'CashOnHand'),
        'asset_fixed': ('Fixed Asset', 'FurnitureAndFixtures'),
        'asset_current': ('Other Current Asset', 'Inventory'),
        'income': ('Income', 'SalesOfProductIncome'),
        'asset_receivable': ('Accounts Receivable', 'AccountsReceivable'),
        'liability_current': ('Other Current Liability', 'OtherCurrentLiabilities'),
        'liability_payable': ('Accounts Payable', 'AccountsPayable'),
        'expense': ('Expense', 'Travel'),
        'equity_unaffected': ('Other Current Liability', 'OtherCurrentLiabilities'),
        'asset_prepayments': ('Other Expense', 'Depreciation'),
        'asset_non_current': ('Other Expense', 'Depreciation'),
        'liability_non_current': ('Other Expense', 'Depreciation'),
        'expense_depreciation': ('Other Expense', 'Depreciation'),
        'expense_direct_cost': ('Cost of Goods Sold', 'SuppliesMaterialsCogs'),
        'liability_qb_1': ('Accounts Payable', 'Inventory'),
        'asset_qb_1': ('Accounts Receivable', 'Inventory'),
        'expense_qb_1': ('Expense', 'Inventory'),
        'liability_qb_2': ('Other Current Liability', 'Inventory'),
        'asset_qb_2': ('Other Current Asset', 'Inventory'),
        'asset_qb_3': ('Bank', 'Inventory'),
        'expense_qb_2': ('Cost of Goods Sold', 'Inventory'),
        'expense_qb_3': ('Other Expense', 'Inventory'),
        'expense_qb_4': ('Other Income', 'Inventory'),
        'liability_qb_4': ('Credit Card', 'Inventory'),
        'liability_qb_3': ('Long Term Liability', 'Inventory'),
        'equity_qb_1': ('Equity', 'Inventory'),
        'asset_qb_4': ('Fixed Asset', 'Inventory'),
        'asset_qb_5': ('Other Assets', 'Inventory'),
    }

    def export_account(self, method, arguments):
        """Export Account data"""    
        _logger.debug("Start calling QBO api %s", method)
        account_type_key = arguments[1].account_type
        account_type, account_sub_type = self.ACCOUNT_TYPE_MAP.get(account_type_key, (account_type_key, None))
        # Special handling for expense types not in map
        if not account_sub_type and account_type_key.startswith('expense'):
            account_type = 'Cost of Goods Sold'
            account_sub_type = 'SuppliesMaterialsCogs'

        result_dict = {
            "Name": arguments[1].name,
            "AccountType": account_type,
            "AccountSubType": account_sub_type or None
        }
        if '?operation=update&minorversion=75' in self.get_api_method(method, arguments):
            result = self.importer_updater(method, arguments)
            result_dict.update({
                "sparse": result['Account']['sparse'],
                "Id": result['Account']['Id'],
                "SyncToken": result['Account']['SyncToken'],
            })
        res = self.export(method, result_dict, arguments)
        res_dict = res.json() if res else None
        errors_dict = None if res else res.json()
        return {
            'status': res.status_code if res else None,
            'data': res_dict or {},
            'applied_data': result_dict,
            'errors': errors_dict or {},
            'name': arguments[1]
        }