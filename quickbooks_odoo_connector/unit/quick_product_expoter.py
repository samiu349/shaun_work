import logging
from .backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QboProductExport(QuickExportAdapter):
    """ Models for QBO customer export """

    def export_product(self, method, arguments):
        """Export Product data to QBO"""
        _logger.debug("Start calling QBO api %s", method)
        product = arguments[1]

        asset_value = getattr(getattr(self.quick, "asset_account_ref", None), "quickbook_id", None)
        product_type = str(product.type)
        if product_type == 'consu':
            if product.is_storable:
                type_product = "Inventory"
                track_all = True
            else:
                type_product = "NonInventory"
                track_all = False
        elif product_type == 'service':
            type_product = 'Service'
            track_all = False
        else:
            type_product = product_type
            track_all = False

        income_id = product.env['account.account'].search(
            [('id', '=', product.property_account_income_id.id)]
        ).quickbook_id
        exp_id = product.env['account.account'].search(
            [('id', '=', product.property_account_expense_id.id)]
        ).quickbook_id
        value = getattr(product.taxes_id, "quickbook_id", None)

        result_dict = {
            "Name": product.name or None,
            "Description": product.description_sale or None,
            "Active": product.active,
            "UnitPrice": product.list_price or None,
            "Type": type_product,
            "IncomeAccountRef": {"value": income_id or ''},
            "PurchaseDesc": product.description_purchase or None,
            "PurchaseCost": product.standard_price,
            "ExpenseAccountRef": {"value": exp_id or None},
            "AssetAccountRef": {"value": asset_value or None},
            "InvStartDate": product.create_date.strftime("%Y-%m-%d %H:%M:%S"),
            "SalesTaxCodeRef": {"value": value or None},
        }

        if type_product == 'Inventory':
            result_dict.update({
                "QtyOnHand": product.qty_available or 0,
                "TrackQtyOnHand": track_all,
            })
       
        if product.categ_id:
            if not product.categ_id.quickbook_id:
                product.categ_id.backend_id = product.backend_id.id
                product.categ_id.export_product_category_data(product.backend_id)
            if product.categ_id.quickbook_id:
                result_dict.update({
                    "SubItem": True,
                    "ParentRef": {
                        "value": str(product.categ_id.quickbook_id),
                        "name": product.categ_id.quickbook_name or product.categ_id.name,
                    },
                })

        if product.default_code:
            result_dict["Sku"] = product.default_code

        if '?operation=update&minorversion=75' in self.get_api_method(method, arguments):
            result = self.importer_updater(method, arguments)
            result_dict.update({
                "sparse": result['Item']['sparse'],
                "Id": result['Item']['Id'],
                "SyncToken": result['Item']['SyncToken']
            })
        res = self.export(method, result_dict, arguments)
        res_dict = res.json() if res else None
        errors_dict = None if res else res.json()
        return {
            'status': res.status_code if res else None,
            'data': res_dict or {},
            'applied_data': result_dict,
            'errors': errors_dict or {},
            'name': product
        }