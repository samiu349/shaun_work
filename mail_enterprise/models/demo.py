from odoo import models, fields


class MailEnterpriseDemo(models.Model):
    _name = "mail.enterprise"
    _description = "Mail Enterprise Demo"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    name = fields.Char("Subject", required=True, tracking=True)
    description = fields.Text("Description")
