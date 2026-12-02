import unittest
from datetime import date
from decimal import Decimal

from proteus import Model
from trytond.modules.account.tests.tools import (
    create_chart, create_fiscalyear, get_accounts)
from trytond.modules.account_stock_continental.tests.tools import (
    add_stock_accounts)
from trytond.modules.company.tests.tools import create_company, get_company
from trytond.tests.test_tryton import drop_db
from trytond.tests.tools import activate_modules


class TestReceivedDraftAccounting(unittest.TestCase):

    def setUp(self):
        drop_db()
        super().setUp()

    def tearDown(self):
        drop_db()
        super().tearDown()

    def test(self):
        activate_modules([
                'stock_shipment_prevent_cancel',
                'account_stock_continental',
                ], create_company, create_chart)
        company = get_company()
        fiscalyear = create_fiscalyear(today=date.today())
        fiscalyear.account_stock_method = 'continental'
        fiscalyear.click('create_period')
        accounts = add_stock_accounts(get_accounts())
        stock = accounts['stock']
        stock_in = accounts['stock_expense']
        stock_out, = stock_in.duplicate()

        Party = Model.get('party.party')
        supplier = Party(name='Supplier')
        supplier.save()
        Category = Model.get('product.category')
        category = Category(name='Account Category', accounting=True,
            account_expense=accounts['expense'],
            account_revenue=accounts['revenue'], account_stock=stock,
            account_stock_in=stock_in, account_stock_out=stock_out)
        category.save()
        Uom = Model.get('product.uom')
        unit, = Uom.find([('name', '=', 'Unit')])
        Template = Model.get('product.template')
        template = Template(name='Product', type='goods', default_uom=unit,
            cost_price_method='average', account_category=category)
        template.save()
        product, = template.products
        product.cost_price = Decimal('0')
        product.save()

        Location = Model.get('stock.location')
        warehouse, = Location.find([('code', '=', 'WH')])
        Shipment = Model.get('stock.shipment.in')

        initial = Shipment(supplier=supplier, warehouse=warehouse)
        initial.incoming_moves.new(
            product=product, unit=unit, quantity=10,
            from_location=supplier.supplier_location,
            to_location=warehouse.input_location, company=company,
            unit_price=Decimal('2'), currency=company.currency)
        initial.click('receive')

        shipment = Shipment(supplier=supplier, warehouse=warehouse)
        shipment.incoming_moves.new(product=product, unit=unit, quantity=10,
            from_location=supplier.supplier_location,
            to_location=warehouse.input_location, company=company,
            unit_price=Decimal('6'), currency=company.currency)

        shipment.click('receive')
        incoming, = shipment.incoming_moves
        first_account_move, = incoming.account_moves
        self.assertEqual(first_account_move.state, 'posted')
        stock.reload()
        self.assertEqual(stock.balance, Decimal('80'))

        shipment.click('draft')
        incoming.reload()
        self.assertEqual(incoming.state, 'draft')
        AccountMove = Model.get('account.move')
        first_cancel, = AccountMove.find([
                ('origin', '=', str(first_account_move)),
                ])
        self.assertEqual(first_cancel.state, 'posted')
        first_cost_move, = AccountMove.find([
                ('stock_shipment_in', '=', shipment.id),
                ('origin', '=', str(product)),
                ])
        self.assertEqual(first_cost_move.state, 'posted')
        stock.reload()
        draft_balance = stock.balance

        shipment.click('receive')
        incoming.reload()
        self.assertEqual(len(incoming.account_moves), 2)
        second_account_move = max(incoming.account_moves, key=lambda m: m.id)
        first_cost_cancel, = AccountMove.find([
                ('origin', '=', str(first_cost_move)),
                ])
        self.assertEqual(first_cost_cancel.state, 'posted')
        stock.reload()
        self.assertEqual(stock.balance, Decimal('80'))
        duplicate_cancel, = first_cancel.duplicate()
        self.assertEqual(duplicate_cancel.state, 'draft')

        shipment.click('draft')
        incoming.reload()
        self.assertEqual(incoming.state, 'draft')
        self.assertEqual(len(AccountMove.find([
                    ('origin', '=', str(first_account_move)),
                    ])), 1)
        self.assertFalse(AccountMove.find([
                    ('id', '=', duplicate_cancel.id),
                    ]))
        second_cancel, = AccountMove.find([
                ('origin', '=', str(second_account_move)),
                ])
        self.assertEqual(second_cancel.state, 'posted')
        self.assertEqual(len(AccountMove.find([
                    ('stock_shipment_in', '=', shipment.id),
                    ('origin', '=', str(product)),
                    ])), 2)
        stock.reload()
        self.assertEqual(stock.balance, draft_balance)
