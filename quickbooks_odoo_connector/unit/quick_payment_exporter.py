import logging
from . backend_adapter import QuickExportAdapter
from ..unit.quick_invoice_exporter import QboInvoiceExport
from ..unit.backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)


class QboPaymentExport(QuickExportAdapter):
    """ Models for QBO payment export """
    def _export_payment_or_billpayment(self, method, arguments, is_payment=True):
        """Export payment or billpayment data to QBO"""
        _logger.debug("Start calling QBO api %s", method)
        obj = arguments[1]

        if is_payment:
            # Ensure invoice is exported before payment
            inv_id = None
            if not obj.reconciled_invoice_ids.quickbook_id:
                backend = obj.backend_id
                export = QboInvoiceExport(backend)
                method_1 = 'invoice'
                i_id = [None, obj.reconciled_invoice_ids]
                res1 = export.export_invoice(method_1, i_id)
                if 'Invoice' in res1['data']:
                    inv_id = res1['data']['Invoice']['Id']
                    obj.reconciled_invoice_ids.quickbook_id = inv_id
                else:
                    return {
                        'status': res1['status'],
                        'data': res1['data'],
                        'applied_data': {'Invoice not found regarding this payment'},
                        'errors': res1 or {},
                        'name': obj
                    }
            result_dict = {
                "CustomerRef": {"value": obj.partner_id.quickbook_id},
                "TotalAmt": obj.reconciled_invoice_ids.amount_total,
                "Line": [{
                    "Amount": obj.amount,
                    "LinkedTxn": [{
                        "TxnId": obj.reconciled_invoice_ids.quickbook_id or inv_id,
                        "TxnType": "Invoice"
                    }]
                }]
            }
            api_method = 'payment'
        else:
            result_dict = {
                "VendorRef": {"value": obj.partner_id.quickbook_id},
                "TotalAmt": obj.reconciled_bill_ids.amount_total,
                "PayType": "Check" if (obj.payment_method_id.name in ["Manual", "Check"]) else "CreditCard",
                "CheckPayment": {
                    "BankAccountRef": {
                        "name": obj.journal_id.default_account_id.name,
                        "value": obj.journal_id.default_account_id.quickbook_id
                    }
                },
                "Line": [{
                    "Amount": obj.amount,
                    "LinkedTxn": [{
                        "TxnId": obj.reconciled_bill_ids.quickbook_id,
                        "TxnType": "Bill"
                    }]
                }]
            }
            api_method = 'billpayment'

        if obj.currency_id:
            result_dict["CurrencyRef"] = {"value": str(obj.currency_id.name)}

        if '?operation=update&minorversion=75' in self.get_api_method(api_method, arguments):
            result = self.importer_updater(api_method, arguments)
            key = 'Payment' if is_payment else 'BillPayment'
            if key in result:
                result_dict.update({
                    "sparse": result[key].get('sparse'),
                    "Id": result[key].get('Id'),
                    "SyncToken": result[key].get('SyncToken'),
                })

        res = self.export(api_method, result_dict, arguments)
        res_dict = res.json() if res else None
        errors_dict = None if res else res.json()
        return {
            'status': res.status_code if res else None,
            'data': res_dict or {},
            'applied_data': result_dict,
            'errors': errors_dict or {},
            'name': obj
        }

    def export_payment(self, method, arguments):
        return self._export_payment_or_billpayment(method, arguments, is_payment=True)

    def export_billpayment(self, method, arguments):
        return self._export_payment_or_billpayment(method, arguments, is_payment=False)