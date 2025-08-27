import logging
from .backend_adapter import QuickExportAdapter


_logger = logging.getLogger(__name__)


class QboSalesOrderExport(QuickExportAdapter):
    """Models for QBO Sales Order export"""
    def export_sales_receipt(self, method, arguments):
        """Export sales receipt or estimate data to QBO"""
        _logger.debug("Start calling QBO api %s", method)
        order = arguments[1]
        temp_array = []
        staxcodeqb_id = None
        discount_total = 0

        # Calculate total discount and total amount
        for line in order.order_line:
            discount_value = (line.product_uom_qty * line.price_unit) * line.discount / 100
            discount_total += discount_value

        # Prepare line items
        for order_line in order.order_line:
            product_template = order.env['product.template'].search(
                [('name', '=', order_line.product_id.name)], limit=1)
            taxcoderef = "TAX" if order_line.tax_id else "NON"
            if order_line.tax_id:
                staxcodeqb_id = order_line.tax_id.quickbook_id

            amount = order_line.product_uom_qty * order_line.price_unit
            line_dict = {
                "Description": order_line.name or None,
                "Amount": amount,
                "DetailType": "SalesItemLineDetail",
                "SalesItemLineDetail": {
                    "ItemRef": {"value": product_template.quickbook_id or None},
                    "UnitPrice": order_line.price_unit or None,
                    "Qty": order_line.product_uom_qty or None,
                    "TaxCodeRef": {"value": taxcoderef},
                },
                "LineNum": order_line.sequence,
                "Id": order_line.quickbook_id or None,
            }

            # Set correct tax code for non-US companies
            if order.env.company.partner_id.country_id.code != 'US' and staxcodeqb_id:
                line_dict["SalesItemLineDetail"]["TaxCodeRef"]["value"] = staxcodeqb_id

            temp_array.append(line_dict)

        # Add discount line if discount exists
        if discount_total:
            discount_account_id = order.env['account.account'].search([('name', '=', 'Discounts')], limit=1).quickbook_id
            discount_line = {
                "DetailType": "DiscountLineDetail",
                "Amount": discount_total,
                "DiscountLineDetail": {
                    "DiscountAccountRef": {
                        "name": 'Discounts given',
                        "value": discount_account_id or None
                    },
                    "PercentBased": False
                }
            }
            temp_array.append(discount_line)

        result_dict = {
            "Line": temp_array,
            "TxnTaxDetail": {
                "TxnTaxCodeRef": {
                    "value": staxcodeqb_id or None
                },
            },
            "CustomerRef": {
                "value": order.partner_id.quickbook_id,
            },
            "TxnDate": order.date_order.strftime("%Y-%m-%d %H:%M:%S"),
        }

        # Set transaction status
        state_map = {
            'draft': "Pending",
            'sale': "Accepted",
            'cancel': "Rejected"
        }
        result_dict["TxnStatus"] = state_map.get(order.state, "Pending")

        # Set currency if available
        if order.pricelist_id:
            result_dict["CurrencyRef"] = {
                "value": str(order.pricelist_id.currency_id.name)
            }

        # Handle update operation
        if '?operation=update&minorversion=75' in self.get_api_method(method, arguments):
            result = self.importer_updater(method, arguments)
            if 'Estimate' in result:
                result_dict.update({
                    "sparse": result['Estimate']['sparse'],
                    "Id": result['Estimate']['Id'],
                    "SyncToken": result['Estimate']['SyncToken'],
                })
            else:
                result_dict.update({
                    "sparse": result['SalesReceipt']['sparse'],
                    "Id": result['SalesReceipt']['Id'],
                    "SyncToken": result['SalesReceipt']['SyncToken'],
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