# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from collections import defaultdict

from trytond.model import fields
from trytond.pool import Pool, PoolMeta
from trytond.transaction import Transaction


class AccountMove(metaclass=PoolMeta):
    __name__ = 'account.move'

    stock_shipment_in = fields.Many2One(
        'stock.shipment.in', "Supplier Shipment", readonly=True,
        ondelete='RESTRICT')


class Product(metaclass=PoolMeta):
    __name__ = 'product.product'

    def _update_cost_price_move(self, amount, company, period, date):
        move = super()._update_cost_price_move(
            amount, company, period, date)
        shipment_id = Transaction().context.get('stock_shipment_in')
        if shipment_id:
            ShipmentIn = Pool().get('stock.shipment.in')
            move.stock_shipment_in = ShipmentIn(shipment_id)
        return move


class ShipmentIn(metaclass=PoolMeta):
    __name__ = 'stock.shipment.in'

    @classmethod
    def _cancel_account_moves(cls, account_moves):
        AccountMove = Pool().get('account.move')
        delete_moves = [m for m in account_moves if m.state == 'draft']
        posted_moves = [m for m in account_moves if m.state == 'posted']
        reversals = defaultdict(list)
        for reversal in AccountMove.search([
                    ('origin', 'in', [str(m) for m in posted_moves]),
                    ]):
            reversals[str(reversal.origin)].append(reversal)
        cancel_moves = []
        for account_move in posted_moves:
            origin = str(account_move)
            origin_reversals = reversals[origin]
            posted_reversals = [m for m in origin_reversals
                if m.state == 'posted']
            draft_reversals = [m for m in origin_reversals
                if m.state == 'draft']
            if posted_reversals:
                delete_moves.extend(draft_reversals)
            elif draft_reversals:
                cancel_moves.append(draft_reversals.pop(0))
                delete_moves.extend(draft_reversals)
            else:
                # Keep the default account move origin on cancellations so a
                # later draft cycle can identify the reversed account move.
                cancel_moves.append(account_move.cancel())
        if delete_moves:
            AccountMove.delete(delete_moves)
        if cancel_moves:
            AccountMove.save(cancel_moves)
            AccountMove.post(cancel_moves)

    @classmethod
    def draft(cls, shipments):
        received = [s for s in shipments if s.state == 'received']
        stock_moves = [m for s in received for m in s.incoming_moves
            if m.state == 'done']
        account_moves = [a for m in stock_moves for a in m.account_moves]

        super().draft(shipments)

        cls._cancel_account_moves(account_moves)

    @classmethod
    def receive(cls, shipments):
        pool = Pool()
        AccountMove = pool.get('account.move')
        Product = pool.get('product.product')
        draft = [s for s in shipments if s.state == 'draft']
        cost_moves = AccountMove.search([
                ('stock_shipment_in', 'in', [s.id for s in draft]),
                ])
        cost_moves = [m for m in cost_moves
            if isinstance(m.origin, Product)]
        cls._cancel_account_moves(cost_moves)

        super().receive(shipments)
