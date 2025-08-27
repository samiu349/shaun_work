import logging
from .backend_adapter import QuickExportAdapter
from requests_oauthlib import OAuth1, OAuth2Session
from odoo.http import request
from odoo import _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

class QboProductCategoryExport(QuickExportAdapter):
    """Models for QBO product category export"""

    def get_api(self, name):
        if self.quick.type == 'oauth1':
            headeroauth = OAuth1(
                self.quick.client_key, self.quick.client_secret,
                self.quick.resource_owner_key, self.quick.resource_owner_secret,
                signature_type='auth_header'
            )
        elif self.quick.type == 'oauth2':
            headeroauth = OAuth2Session(self.quick.client_key)
        else:
            raise UserError(_("Unknown OAuth type for QBO connection."))

        headers = {
            'Authorization': 'Bearer %s' % self.quick.access_token,
            'content-type': 'application/json',
            'accept': 'application/json'
        }
        ris = (
            f"{self.quick.location}{self.quick.company_id}"
            f"/query?query=select * from Item where type='Category' and Name='{name}'&minorversion=75"
        )
        response = headeroauth.get(ris, headers=headers)
        res1 = response.json()
        if res1:
            res1['status'] = response.status_code
        return res1

    def update_category(self, method, arguments, result_dict):
        if '?operation=update&minorversion=75' in self.get_api_method(method, arguments):
            result = self.importer_updater(method, arguments)
            result_dict.update({
                "sparse": result['Item']['sparse'],
                "Id": result['Item']['Id'],
                "SyncToken": result['Item']['SyncToken'],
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

    def export_product_category(self, method, arguments, backend):
        """Export Product category"""
        _logger.debug("Start calling QBO api %s", method)
        name = arguments[1].name
        self.category_list = []
        if arguments[1] and arguments[1].parent_id:
            val_list = self.recur(name, method, arguments)
            self.export_parent_category(method, arguments, val_list, backend)
            return {'status': 700, 'data': {}, 'name': arguments[1]}
        else:
            res1 = self.get_api(name)
            cat = request.env['product.category'].search([('name', '=', name)], limit=1)
            if res1.get('QueryResponse', {}).get('Item'):
                item = res1['QueryResponse']['Item'][0]
                vals = {
                    'quickbook_id': item.get('Id'),
                    'backend_id': backend.id,
                    'quickbook_name': item.get('FullyQualifiedName', '')
                }
                cat.write(vals)
                cat.env.cr.commit()
                return {'status': 700, 'data': res1 or {}, 'applied_data': vals, 'name': arguments[1]}
            elif res1.get('status') == 555:
                return {'status': 555, 'data': res1 or {}, 'name': arguments[1]}
            else:
                result_dict = {
                    "SubItem": False,
                    "Type": "Category",
                    "Name": name
                }
                return self.update_category(method, arguments, result_dict)

    def recur(self, name, method, arguments):
        """Recursively collect category names up to the root."""
        category = request.env['product.category'].search([('name', '=', name)], limit=1)
        if category.parent_id:
            self.category_list.append(category.name)
            self.recur(category.parent_id.name, method, arguments)
        else:
            self.category_list.append(category.name)
            self.category_list.reverse()
        return self.category_list

    def export_parent_category(self, method, arguments, category_list, backend):
        """Export parent categories in order."""
        id_list = []
        for idx, categ in enumerate(category_list):
            res1 = self.get_api(categ)
            cat = request.env['product.category'].search([('name', '=', categ)], limit=1)
            item = res1.get('QueryResponse', {}).get('Item', [{}])[0] if res1.get('QueryResponse', {}).get('Item') else {}
            quickbook_id = item.get('Id')
            fully_qualified_name = item.get('FullyQualifiedName', '')

            if idx == 0:
                if quickbook_id:
                    id_list.append(int(quickbook_id))
                    vals = {
                        'quickbook_id': quickbook_id,
                        'backend_id': backend.id,
                        'quickbook_name': fully_qualified_name
                    }
                    cat.write(vals)
                    cat.env.cr.commit()
                else:
                    result_dict = {
                        "SubItem": False,
                        "Type": "Category",
                        "Name": categ
                    }
                    res2 = self.update_category(method, arguments, result_dict)
                    item2 = res2.get('data', {}).get('Item', {})
                    if res2['status'] in [200, 201] and item2:
                        id_list.append(int(item2['Id']))
                        vals = {
                            'quickbook_id': item2['Id'],
                            'backend_id': backend.id,
                            'quickbook_name': item2.get('FullyQualifiedName', '')
                        }
                        cat.write(vals)
                        cat.env.cr.commit()
                    elif res2['name'].quickbook_id:
                        id_list.append(int(res2['name'].quickbook_id))
            else:
                if quickbook_id:
                    id_list.append(int(quickbook_id))
                    vals = {
                        'quickbook_id': quickbook_id,
                        'backend_id': backend.id,
                        'quickbook_name': fully_qualified_name
                    }
                    cat.write(vals)
                    cat.env.cr.commit()
                else:
                    parent_name = category_list[idx - 1]
                    parent_id = id_list[idx - 1] if idx - 1 < len(id_list) else None
                    result_dict = {
                        "SubItem": True,
                        "Type": "Category",
                        "Name": categ,
                        "ParentRef": {
                            "name": parent_name,
                            "value": parent_id,
                        },
                    }
                    res2 = self.update_category(method, arguments, result_dict)
                    item2 = res2.get('data', {}).get('Item', {})
                    if res2['status'] in [200, 201] and item2:
                        id_list.append(int(item2['Id']))
                        vals = {
                            'quickbook_id': item2['Id'],
                            'backend_id': backend.id,
                            'quickbook_name': item2.get('FullyQualifiedName', '')
                        }
                        cat.write(vals)
                        cat.env.cr.commit()
                    elif res2['name'].quickbook_id:
                        id_list.append(int(res2['name'].quickbook_id))