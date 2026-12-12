"""Device preparation, execution and externally visible result handling."""

from ..fitter.service import predict
from ..imagebank.contracts import Manifest
from ..imagebank.service import check_request
from ..transport.contracts import LayoutError, identity, integer
from .contracts import Capabilities, Delivery, Outcome
from .history import account, receipts


class Device:
    def __init__(self, store):
        self.store = store

    def configure(self, board, payload, previous=None):
        board = identity(board, "board")
        values = Capabilities.parse(payload)
        expected = None if previous is None else integer(previous, "board generation", minimum=1)
        after = self.store.configure_board(board, values.to_wire(), expected)
        return {"board": board, "generation": after.generation, "cycles": values.to_wire()}

    def prepare(self, board, ticket, description):
        board, ticket = identity(board, "board"), identity(ticket, "ticket")
        delivery = Delivery.parse(description)
        record = self.store.prepare(ticket, board, delivery.to_wire(), validate=validate_request)
        current = self.store.board(board)
        return describe(record, Capabilities.parse(current.capability))

    def complete(self, ticket):
        ticket = identity(ticket, "ticket")
        record = self.store.finish(ticket, settle)
        return record.to_wire()

    def status(self, ticket):
        return self.store.request(identity(ticket, "ticket")).to_wire()

    def history(self, board, limit, after=None):
        board = identity(board, "board")
        limit = integer(limit, "receipt page size", minimum=1, maximum=100)
        page_after = identity(after, "ticket") if after is not None else ""
        records = self.store.requests(board, page_after, limit+1)
        payload, following = receipts(records, limit)
        return {
            "board": board,
            "receipts": payload,
            "after": following,
            "accounting": account(records[:limit]),
        }



def validate_request(payload, fields):
    image = Manifest.read(payload)
    delivery = Delivery.from_wire(fields)
    check_request(image, delivery.x, delivery.z)


def describe(record, capabilities):
    description = record.to_wire()
    if description["decision"] is None:
        channel = description["input"]["channel"]
        description["reported_cycles"] = capabilities.cycles(channel)
    return description


def choose(image, profile, stored, budget, request):
    if image.cycles > budget:
        return Outcome("cycles", stored, profile, 0)
    if request.tolerance < image.error:
        return Outcome("tolerance", stored, profile, 0)
    return Outcome("issued", stored, profile, image.cycles, predict(image.terms[0], request.x))


def settle(record, current, payload):
    image = Manifest.read(payload)
    request = Delivery.from_wire(record.inputs)
    check_request(image, request.x, request.z)
    if current.active != record.image:
        return Outcome("image-changed", record.image, current.generation, 0).to_wire()
    current_cycles = Capabilities.parse(current.capability).cycles(request.channel)
    if current_cycles == 0:
        return Outcome("lane-closed", record.image, current.generation, 0).to_wire()
    if record.profile > current.generation:
        raise LayoutError("stored board generation is impossible")
    return choose(image, current.generation, record.image, current_cycles, request).to_wire()
