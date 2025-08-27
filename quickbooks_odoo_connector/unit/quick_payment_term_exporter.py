import logging
from .backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)


class QboPaymentTermExport(QuickExportAdapter):
    """ Models for QBO PaymentTerm export """

    def export_payment_term(self, method, arguments):
        """ Export PaymentTerm data"""
        _logger.debug("Start calling QBO api %s", method)

        if arguments[1]:
            if arguments[1].line_ids[0].days == 0:
                typed = 'DATE_DRIVEN'
                due_date = 0
            else:
                typed = 'STANDARD'
                due_date = arguments[1].line_ids[0].days

        result_dict = {
            "Name": arguments[1].name,
            "Active": arguments[1].active,
            "Type": typed,
            "DueDays": due_date,
        }
        if '?operation=update&minorversion=75' in self.get_api_method(method, arguments):
            result = self.importer_updater(method, arguments)
            result_dict.update({
                "sparse": result['Term']['sparse'],
                "Id": result['Term']['Id'],
                "SyncToken": result['Term']['SyncToken'], })
        res = self.export(method, result_dict, arguments)
        if res:
            res_dict = res.json()
            errors_dict = None
        else:
            res_dict = None
            errors_dict = res.json()
        return {'status': res.status_code, 'data': res_dict or {}, 'applied_data': result_dict,'errors': errors_dict or {}, 'name': arguments[1]}