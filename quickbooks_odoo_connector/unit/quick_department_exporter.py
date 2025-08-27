import logging
from .backend_adapter import QuickExportAdapter

_logger = logging.getLogger(__name__)

class QboDepartmentExport(QuickExportAdapter):
    """Models for QBO Department export"""

    def export_department(self, method, arguments):
        """Export department data to QBO"""
        _logger.debug("Start calling QBO api %s", method)
        department = arguments[1]
        result_dict = {
            'Name': department.name,
            'SubDepartment': bool(department.parent_id),
            'FullyQualifiedName': department.name,
            'Active': department.active,
        }
        if department.parent_id:
            result_dict['ParentRef'] = {"value": department.parent_id.quickbook_id or None}

        if '?operation=update&minorversion=75' in self.get_api_method(method, arguments):
            result = self.importer_updater(method, arguments)
            result_dict.update({
                "sparse": result['Department']['sparse'],
                "Id": result['Department']['Id'],
                "SyncToken": result['Department']['SyncToken'],
            })

        res = self.export(method, result_dict, arguments)
        res_dict = res.json() if res else None
        errors_dict = None if res else res.json()
        return {
            'status': res.status_code if res else None,
            'data': res_dict or {},
            'applied_data': result_dict,
            'errors': errors_dict or {},
            'name': department
        }