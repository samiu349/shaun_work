import logging
from .backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QboEmployeeExport(QuickExportAdapter):
    """Models for QBO Employee export"""

    def export_employee(self, method, arguments):
        """Export employee data to QBO"""
        _logger.debug("Start calling QBO api %s", method)
        employee = arguments[1]
        gender = 'Male' if employee.gender == 'male' else 'Female' if employee.gender == 'female' else None

        result_dict = {
            "PrimaryAddr": {
                "Line1": getattr(employee.address_id, "street", '') or '',
                "City": getattr(employee.address_id, "city", '') or '',
                "Country": getattr(getattr(employee.address_id, "country_id", ''), "name", '') or '',
                "PostalCode": getattr(employee.address_id, "zip", '') or '',
            },
            "BillableTime": getattr(employee, "billable_time", '') or '',
            "BillRate": getattr(employee, "bill_rate", '') or '',
            "BirthDate": employee.birthday.strftime('%Y-%m-%d') if employee.birthday else '',
            "Gender": gender,
            "HiredDate": employee.hired_date.strftime('%Y-%m-%d') if employee.hired_date else '',
            "ReleasedDate": getattr(employee, "released_date", '') or '',
            "GivenName": getattr(employee, "first_name", '') or '',
            "MiddleName": getattr(employee, "middle_name", '') or '',
            "FamilyName": getattr(employee, "last_name", '') or '',
            "DisplayName": employee.name,
            "PrintOnCheckName": employee.name,
            "Active": employee.active,
            "PrimaryPhone": {"FreeFormNumber": getattr(employee, "work_phone", '')},
            "Mobile": {"FreeFormNumber": getattr(employee, "mobile_phone", '')},
            "PrimaryEmailAddr": {"Address": getattr(employee, "work_email", '')},
        }

        if '?operation=update&minorversion=75' in self.get_api_method(method, arguments):
            result = self.importer_updater(method, arguments)
            result_dict.update({
                "sparse": result['Employee']['sparse'],
                "Id": result['Employee']['Id'],
                "SyncToken": result['Employee']['SyncToken'],
            })

        res = self.export(method, result_dict, arguments)
        res_dict = res.json() if res else None
        errors_dict = None if res else res.json()
        return {
            'status': res.status_code if res else None,
            'data': res_dict or {},
            'applied_data': result_dict,
            'errors': errors_dict or {},
            'name': employee
        }