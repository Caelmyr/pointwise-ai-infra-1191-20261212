"""Versioned journal and atomic calibration sample transactions."""

from contextlib import contextmanager
import sqlite3

from .contracts import (
    Board, Conflict, Missing, RequestRecord, Run, SCHEMA, Snapshot, json_text, read_json,
)


class Store:
    def __init__(self, path):
        self.connection = sqlite3.connect(path, isolation_level=None, timeout=5)
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.executescript(SCHEMA)

    def close(self):
        self.connection.close()

    @contextmanager
    def transaction(self):
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            yield self
        except BaseException:
            self.connection.rollback()
            raise
        else:
            self.connection.commit()

    def query_one(self, sql, values, label):
        row = self.connection.execute(sql, values).fetchone()
        if row is None:
            raise Missing(label)
        return row

    def create_run(self, run, policy):
        with self.transaction():
            self.connection.execute("INSERT OR IGNORE INTO runs VALUES (?, 0, ?)", (run, json_text(policy)))
            config = self.run(run)
            if config.policy != policy:
                raise Conflict("run already has a different policy")
            return config

    def run(self, run):
        name, epoch, policy = self.query_one("SELECT * FROM runs WHERE run=?", (run,), run)
        return Run(name, epoch, read_json(policy))

    def snapshot(self, run):
        with self.transaction():
            config = self.run(run)
            values = self.connection.execute(
                "SELECT payload FROM samples WHERE run=? ORDER BY source, position", (run,)
            )
            return Snapshot(config, tuple(read_json(payload) for payload, in values))

    def insert_points(self, run, points):
        with self.transaction():
            config = self.run(run)
            inserted = 0
            for point in points:
                payload = json_text(point)
                key = (run, point["source"], point["index"])
                if self.connection.execute(
                    "INSERT OR IGNORE INTO samples VALUES (?, ?, ?, ?)", (*key, payload),
                ).rowcount:
                    inserted += 1
                    continue
                old, = self.query_one(
                    "SELECT payload FROM samples WHERE run=? AND source=? AND position=?", key, str(key),
                )
                if old != payload:
                    raise Conflict(f"conflicting sample at {point['source']}:{point['index']}")
            if inserted:
                self.connection.execute("UPDATE runs SET epoch=epoch+1 WHERE run=?", (run,))
            return inserted, config.epoch + bool(inserted)

    def publish(self, image, run, epoch, payload):
        with self.transaction():
            if self.run(run).epoch != epoch:
                raise Conflict("sample set changed during image compilation")
            self.connection.execute(
                "INSERT OR IGNORE INTO images VALUES (?, ?, ?, ?)", (image, run, epoch, json_text(payload)),
            )
            if self.image(image) != payload:
                raise Conflict("image identity collision")

    def image(self, image):
        value, = self.query_one("SELECT payload FROM images WHERE image=?", (image,), image)
        return read_json(value)

    def board(self, board):
        name, generation, capability, active = self.query_one(
            "SELECT * FROM boards WHERE board=?", (board,), board,
        )
        return Board(name, generation, read_json(capability), active)

    def configure_board(self, board, capability, previous):
        with self.transaction():
            if previous is None:
                self.connection.execute(
                    "INSERT OR IGNORE INTO boards VALUES (?, 1, ?, NULL)", (board, json_text(capability)),
                )
                now = self.board(board)
                if now.generation != 1 or now.capability != capability:
                    raise Conflict("board already has a capability register")
                return now
            now = self.board(board)
            if now.generation != previous:
                raise Conflict("capability generation has moved")
            self.connection.execute(
                "UPDATE boards SET generation=generation+1, capability=? WHERE board=?",
                (json_text(capability), board),
            )
            return self.board(board)

    def install(self, board, image, previous):
        with self.transaction():
            current = self.board(board)
            if current.generation != previous:
                raise Conflict("capability generation has moved")
            self.image(image)
            self.connection.execute("UPDATE boards SET active=? WHERE board=?", (image, board))
            return self.board(board)

    def request(self, ticket):
        row = self.query_one("SELECT * FROM requests WHERE ticket=?", (ticket,), ticket)
        return RequestRecord.from_row(row)

    def prepare(self, ticket, board, inputs, validate=None):
        with self.transaction():
            try:
                replay = self.request(ticket)
            except Missing:
                current = self.board(board)
                if current.active is None:
                    raise Conflict("board has no active image") from None
                if validate is not None:
                    validate(self.image(current.active), inputs)
                self.connection.execute(
                    "INSERT INTO requests VALUES (?, ?, ?, ?, ?, NULL)",
                    (ticket, board, current.generation, current.active, json_text(inputs)),
                )
                return self.request(ticket)
            if replay.board != board or replay.inputs != inputs:
                raise Conflict("ticket already assigned to another request")
            return replay

    def finish(self, ticket, decide):
        with self.transaction():
            request = self.request(ticket)
            if request.decision is None:
                result = decide(request, self.board(request.board), self.image(request.image))
                self.connection.execute(
                    "UPDATE requests SET decision=? WHERE ticket=?", (json_text(result), ticket),
                )
                self.connection.execute(
                    "INSERT OR IGNORE INTO accounting VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        ticket, request.board, result.get("image", request.image),
                        request.inputs["channel"], int(result.get("cycles", 0)),
                        result.get("state", "held"),
                    ),
                )
            return self.request(ticket)

    def images(self, run, max_items):
        self.run(run)
        rows = self.connection.execute(
            "SELECT payload FROM images WHERE run=? ORDER BY epoch DESC, image LIMIT ?",
            (run, max_items),
        )
        return tuple(read_json(payload) for payload, in rows)

    def requests(self, board, after, limit):
        self.board(board)
        records = self.connection.execute(
            "SELECT * FROM requests WHERE board=? AND ticket>? ORDER BY ticket LIMIT ?",
            (board, after, limit),
        )
        return tuple(RequestRecord.from_row(record) for record in records)

    def ledger(self, board, after="", limit=100, ticket=None):
        """Re-readable accounting rows persisted in the same transaction as delivery."""
        self.board(board)
        if ticket is None:
            rows = self.connection.execute(
                "SELECT ticket, image, channel, cycles, state FROM accounting "
                "WHERE board=? AND ticket>? ORDER BY ticket LIMIT ?",
                (board, after, limit),
            )
        else:
            rows = self.connection.execute(
                "SELECT ticket, image, channel, cycles, state FROM accounting "
                "WHERE board=? AND ticket=? LIMIT 1",
                (board, ticket),
            )
        return tuple(
            {"ticket": ticket, "image": image, "channel": channel, "cycles": cycles, "state": state}
            for ticket, image, channel, cycles, state in rows
        )
