import unittest
from fractions import Fraction

from cyclemark.transport.contracts import LayoutError, RowKey, exact, wire_number
from cyclemark.transport.service import decode_block, envelope, group_blocks


class TestTransport(unittest.TestCase):
    def test_sparse_physical_stride_and_mask(self):
        live = {"x": "-0.5", "z": 0, "y": 3}
        raw = envelope("run", "0007", [live, "unreadable", live], offset=4, stride=3, mask=[True, False, True])
        block = decode_block(raw)
        self.assertEqual([point.key.text() for point in block.points], ["0007:4", "0007:10"])
        self.assertEqual((block.slots, block.masked), (3, 1))
        self.assertEqual(block.points[0].x, Fraction(-1, 2))

    def test_tail_block_can_contain_only_padding(self):
        raw = envelope("run", "s", [None], offset=60, mask=[False])
        block = decode_block(raw)
        self.assertEqual(block.points, ())
        self.assertEqual((block.slots, block.masked), (1, 1))

    def test_schema_fields_are_explicit(self):
        raw = envelope("run", "s", [{"axis": 1, "side": -1, "target": 2, "mass": "0.5"}])
        raw["schema"] = 2
        block = decode_block(raw)
        self.assertEqual(block.points[0].weight, Fraction(1, 2))
        raw["schema"] = 1
        with self.assertRaisesRegex(LayoutError, "axis must"):
            decode_block(raw)

    def test_no_implicit_json_float_or_nonfinite(self):
        for bad in (0.5, True, "nan", "-inf", "9e999", "1/4"):
            with self.subTest(bad=bad), self.assertRaises(LayoutError):
                exact(bad, "value")
        self.assertEqual(wire_number(exact("9007199254740993", "value")), "9007199254740993")

    def test_invalid_mask_is_rejected(self):
        for mask in ([1], [], [True, True]):
            raw = envelope("run", "x", [{}], mask=mask)
            with self.subTest(mask=mask), self.assertRaisesRegex(LayoutError, "validity mask"):
                decode_block(raw)

    def test_multiple_run_upload_rejected(self):
        blocks = [
            envelope("r1", "k", [None], mask=[False]),
            envelope("r2", "k", [None], mask=[False]),
        ]
        with self.assertRaisesRegex(LayoutError, "one run"):
            group_blocks({"blocks": blocks})

    def test_row_keys_round_trip_with_leading_zeros(self):
        key = RowKey("0009", 15)
        self.assertEqual(RowKey.parse(key.text()), key)
        with self.assertRaises(LayoutError):
            RowKey.parse("0009:bogus")
