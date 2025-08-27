# -*- coding: utf-8 -*-

import werkzeug
from odoo import http
from odoo.http import request

class Authorize2(http.Controller):
    @http.route('/web/callback', type='http',auth='none', website=True)
    def get_authorized_url(self, state, code, realmId, **kw):
        res = request.env['qb.backend'].sudo().search([])
        if res.connection_by == 'oauth2':
            res.write({
                'company_id': realmId,
                'o2_auth_url': res.redirect_uri + '?' + 'state=%s' % state + '&code=%s' % code + '&realmId=%s' % realmId,
            })
            context = {
                'id': str(res.id),
                'client_key': str(res.client_key),
                'client_secret': str(res.client_secret),
                'company_id': str(res.company_id),
                'redirect_uri': str(res.redirect_uri),
                'o2_auth_url': str(res.o2_auth_url),
                'token_url': str(res.token_url),
                'location': str(res.location),
                'scope': str(res.scope)
            }
            res.qb_auth_o2_auto_step2(context)

        elif res.connection_by == 'open':
            res.write({
                'company_id': realmId,
                'o2_auth_url': str(res.redirect_uri) + '?' + 'state=%s' % state + '&code=%s' % code + '&realmId=%s' % str(
                    kw.get('company_id') if isinstance(kw.get('company_id'), list) else kw.get('company_id')),
                'client_key': kw.get('client_id'),
                'client_secret': kw.get('client_secret_key'),
                'access_token': kw.get('access_token'),
                'refresh_token': kw.get('refresh_token'),
            })
            context = {
                'id': str(res.id),
                'client_key': kw.get('client_id'),
                'client_secret': kw.get('client_secret_key'),
                'redirect_uri': str(res.redirect_uri),
                'o2_auth_url': str(res.o2_auth_url),
                'token_url': str(res.token_url),
                'location': str(res.location),
                'scope': str(res.scope),
                'access_token': kw.get('access_token'),
            }
        base_url = http.request.env['ir.config_parameter'].sudo().get_param('web.base.url')
        return werkzeug.utils.redirect(base_url)