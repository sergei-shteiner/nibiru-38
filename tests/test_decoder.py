"""Regression and falsification checks against independently transcribed corpora."""

from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from nibiru_decode import (
    TransformationError,
    analyze_cyrillic_shift,
    decode_nibiru,
    encode_nibiru,
)


def fixture(name: str, kind: str) -> str:
    return (ROOT / "data" / f"{name}.{kind}.txt").read_text(encoding="utf-8")


class CorpusTests(unittest.TestCase):
    def test_all_seven_main_lines(self):
        actual = decode_nibiru(fixture("main", "raw"))
        self.assertEqual(actual, fixture("main", "decoded"))
        self.assertEqual(len(actual.splitlines()), 7)
        self.assertIn("МУР2994614\n", actual)
        self.assertIn("тел.доверия", actual)

    def test_three_additional_lines_without_changing_the_rule(self):
        actual = decode_nibiru(fixture("additional", "raw"))
        self.assertEqual(actual, fixture("additional", "decoded"))
        self.assertEqual(len(actual.splitlines()), 3)
        self.assertIn("4019011.4019982", actual)

    def test_both_transcriptions_reconstructed_exactly(self):
        for corpus in ("main", "additional"):
            with self.subTest(corpus=corpus):
                self.assertEqual(
                    encode_nibiru(fixture(corpus, "decoded")), fixture(corpus, "raw")
                )

    def test_layout_is_preserved(self):
        self.assertEqual(decode_nibiru("¥ó¢₧₧\r\n«½¢\n"), "ГИБДД\r\nФСБ\n")
        self.assertEqual(encode_nibiru("ГИБДД\r\nФСБ\n"), "¥ó¢₧₧\r\n«½¢\n")


class InferenceTests(unittest.TestCase):
    def test_bounds_allow_exactly_two_shifts(self):
        report = analyze_cyrillic_shift(fixture("main", "raw"))
        self.assertEqual(report["non_layout_characters"], 149)
        self.assertEqual(report["unique_non_layout_characters"], 40)
        self.assertEqual(report["non_ascii_characters"], 92)
        self.assertEqual(report["min_non_ascii_byte"], "0x9B")
        self.assertEqual(report["max_non_ascii_byte"], "0xD9")
        self.assertEqual(report["candidate_shifts"], [37, 38])
        self.assertEqual(report["candidate_headers"], {
            "37": "Сдкдунм гнбдпзю", "38": "Телефон доверия"
        })

    def test_both_extremes_are_needed(self):
        # A corpus spanning more than the 64-letter target block cannot fit it.
        wide_range = bytes([0x80, 0xD9]).decode("cp437")
        report = analyze_cyrillic_shift(wide_range)
        self.assertEqual(report["candidate_shifts"], [])
        self.assertGreater(report["shift_lower_bound"], report["shift_upper_bound"])

    def test_ascii_only_cannot_identify_a_cyrillic_shift(self):
        with self.assertRaises(TransformationError):
            analyze_cyrillic_shift("5557779")


class ConservativeInputTests(unittest.TestCase):
    def test_hash_and_double_cross_are_distinct(self):
        self.assertEqual(decode_nibiru("#╬"), " ф")
        self.assertEqual(encode_nibiru(" ф"), "#╬")

    def test_nearby_looking_glyphs_are_not_normalized(self):
        self.assertEqual(decode_nibiru("¼½º─"), "ТСНк")
        for unsupported in ("━", "°"):
            with self.subTest(glyph=unsupported):
                with self.assertRaises(TransformationError):
                    decode_nibiru(unsupported)

    def test_unmodelled_raw_bytes_are_not_deleted(self):
        for unsupported in (" ", "\t", "é", "🙂"):
            with self.subTest(glyph=unsupported):
                with self.assertRaises(TransformationError):
                    decode_nibiru(unsupported)

    def test_yo_is_outside_the_inverse_model(self):
        for letter in ("Ё", "ё"):
            with self.subTest(letter=letter):
                with self.assertRaises(TransformationError):
                    encode_nibiru(letter)

    def test_cli_writes_expected_utf8_and_rejects_bad_input(self):
        script = str(ROOT / "src" / "nibiru_decode.py")
        good = subprocess.run(
            [sys.executable, script, "decode", str(ROOT / "data" / "main.raw.txt")],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual(good.stdout, fixture("main", "decoded"))
        bad = subprocess.run(
            [sys.executable, script, "decode", "-"], input="━",
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        self.assertNotEqual(bad.returncode, 0)
        self.assertEqual(bad.stdout, "")
        self.assertIn("U+2501", bad.stderr)


if __name__ == "__main__":
    unittest.main()
