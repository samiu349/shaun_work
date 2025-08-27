import logging
from .backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QboInvoiceExport(QuickExportAdapter):
    """ Models for QBO customer export """
    
    def _export_invoice_or_bill(self, method, arguments, is_invoice=True):
        """
        Export Invoice or Bill data to QBO.
        :param is_invoice: True for invoice, False for bill
        """
        _logger.debug("Start calling QBO api %s", method)
        record = arguments[1]
        temp_array = []
        taxcodeqb_id = None
        discount_total = 0

        # Calculate total discount for invoice
        if is_invoice:
            for line in record.invoice_line_ids:
                discount_total += (line.quantity * line.price_unit) * line.discount / 100

        for order_line in record.invoice_line_ids:
            product_template = record.env['product.template'].search(
                [('name', '=', order_line.product_id.name)], limit=1)
            if order_line.tax_ids:
                taxcoderef = "TAX"
                taxcodeqb_id = order_line.tax_ids.quickbook_id
            else:
                taxcoderef = "NON"

            if is_invoice:
                amount = order_line.quantity * order_line.price_unit
                line_dict = {
                    "Description": order_line.name or None,
                    "Amount": amount,
                    "DetailType": "SalesItemLineDetail",
                    "SalesItemLineDetail": {
                        "ItemRef": {"value": product_template.quickbook_id or None},
                        "UnitPrice": order_line.price_unit,
                        "Qty": order_line.quantity,
                        "TaxCodeRef": {"value": taxcoderef},
                    },
                    "Id": order_line.quickbook_id or None,
                }
                # Set correct tax code for non-US companies
                if record.env.company.partner_id.country_id.code != 'US' and taxcodeqb_id:
                    line_dict["SalesItemLineDetail"]["TaxCodeRef"]["value"] = taxcodeqb_id
                temp_array.append(line_dict)
            else:
                # Bill
                discount = order_line.discount
                if discount:
                    unit_price = order_line.price_subtotal / order_line.quantity
                else:
                    unit_price = order_line.price_unit
                line_dict = {
                    "Description": order_line.name or None,
                    "Amount": order_line.price_subtotal,
                    "DetailType": "ItemBasedExpenseLineDetail",
                    "ItemBasedExpenseLineDetail": {
                        "ItemRef": {"value": product_template.quickbook_id or None},
                        "UnitPrice": unit_price,
                        "Qty": order_line.quantity,
                        "TaxCodeRef": {"value": taxcoderef},
                    },
                    "Id": order_line.quickbook_id or None,
                }
                if record.env.company.partner_id.country_id.code != 'US' and taxcodeqb_id:
                    line_dict["ItemBasedExpenseLineDetail"]["TaxCodeRef"]["value"] = taxcodeqb_id
                temp_array.append(line_dict)

        # Add discount line for invoice if discount exists
        if is_invoice and discount_total:
            discount_account_id = record.env['account.account'].search([('name', '=', 'Discounts')], limit=1).quickbook_id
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

        # Compose result dict
        doc_number = getattr(record, 'doc_number', None)
        doc_number = doc_number if doc_number and doc_number != 'False' else getattr(record, 'name', None)
        value = getattr(getattr(record, 'invoice_payment_term_id', None), 'quickbook_id', None)
        result_dict = {
            "TxnDate": getattr(record, 'invoice_date', None),
            "DocNumber": doc_number,
            "Line": temp_array,
            "TxnTaxDetail": {
                "TxnTaxCodeRef": {"value": taxcodeqb_id or None},
            },
            "DueDate": getattr(record, 'invoice_date_due', None),
            "BillEmail": {
                "Address": getattr(record.partner_id, 'email', None)
            },
            "SalesTermRef": {
                "value": value or None,
            },
        }
        if is_invoice:
            result_dict["CustomerRef"] = {"value": record.partner_id.quickbook_id}
        else:
            result_dict["VendorRef"] = {
                "value": record.partner_id.quickbook_id,
            }

        if getattr(record, 'currency_id', None):
            result_dict["CurrencyRef"] = {"value": str(record.currency_id.name)}

        # Handle update operation
        if '?operation=update&minorversion=75' in self.get_api_method(method, arguments):
            result = self.importer_updater(method, arguments)
            key = 'Invoice' if is_invoice else 'Bill'
            if key in result:
                result_dict.update({
                    "sparse": result[key]['sparse'],
                    "Id": result[key]['Id'],
                    "SyncToken": result[key]['SyncToken'],
                })

        res = self.export(method, result_dict, arguments)
        res_dict = res.json() if res else None
        errors_dict = None if res else res.json()
        return {
            'status': res.status_code if res else None,
            'data': res_dict or {},
            'applied_data': result_dict,
            'errors': errors_dict or {},
            'name': record
        }

    def export_invoice(self, method, arguments):
        return self._export_invoice_or_bill(method, arguments, is_invoice=True)

    def export_bill(self, method, arguments):
        return self._export_invoice_or_bill(method, arguments, is_invoice=False)