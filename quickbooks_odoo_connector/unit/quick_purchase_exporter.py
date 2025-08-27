import logging
from .backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QboPurchaseExport(QuickExportAdapter):
    """Models for QBO purchase order export"""

    def export_purchase_order(self, method, arguments):
        """Export purchase order data to QBO"""
        _logger.debug("Start calling QBO api %s", method)
        order = arguments[1]
        temp_array = []
        ptaxcodeqb_id = None

        for order_line in order.order_line:
            product_template = order.env['product.template'].search(
                [('name', '=', order_line.product_id.name)], limit=1)
            taxcoderef = "TAX" if order_line.taxes_id else "NON"
            if order_line.taxes_id:
                ptaxcodeqb_id = order_line.taxes_id.quickbook_id

            line_dict = {
                "Description": order_line.name or None,
                "Amount": order_line.price_subtotal,
                "DetailType": "ItemBasedExpenseLineDetail",
                "ItemBasedExpenseLineDetail": {
                    "ItemRef": {"value": product_template.quickbook_id or None},
                    "UnitPrice": order_line.price_unit,
                    "Qty": order_line.product_qty,
                    "TaxCodeRef": {"value": taxcoderef},
                },
                "Id": order_line.quickbook_id or None,
            }
            # Set correct tax code for non-US companies
            if order.env.company.partner_id.country_id.code != 'US' and ptaxcodeqb_id:
                line_dict["ItemBasedExpenseLineDetail"]["TaxCodeRef"]["value"] = ptaxcodeqb_id

            temp_array.append(line_dict)

        result_dict = {
            "DocNumber": order.name,
            "POEmail": {"Address": str(order.partner_id.email)},
            "Line": temp_array,
            "TxnTaxDetail": {
                "TxnTaxCodeRef": {"value": ptaxcodeqb_id or None},
            },
            "VendorRef": {
                "value": order.partner_id.quickbook_id,
                "name": order.partner_id.name
            },
        }

        if order.currency_id:
            result_dict["CurrencyRef"] = {"value": str(order.currency_id.name)}

        if '?operation=update&minorversion=75' in self.get_api_method(method, arguments):
            result = self.importer_updater(method, arguments)
            result_dict.update({
                "sparse": result['PurchaseOrder']['sparse'],
                "Id": result['PurchaseOrder']['Id'],
                "SyncToken": result['PurchaseOrder']['SyncToken'],
            })

        res = self.export(method, result_dict, arguments)
        res_dict = res.json() if res else None
        errors_dict = None if res else res.json()
        return {
            'status': res.status_code if res else None,
            'data': res_dict or {},
            'applied_data': result_dict,
            'errors': errors_dict or {},
            'name': order
        }