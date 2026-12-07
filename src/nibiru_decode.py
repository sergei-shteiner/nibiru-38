#!/usr/bin/env python3
"""Reproduce the CP437 glyph / shifted Windows-1251 reading of the Nibiru image.

Only the Python standard library is needed. The input is a manually checked
Unicode transcription of printed glyphs, not an original byte stream or OCR.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


class TransformationError(ValueError):
    """The supplied text contains a character outside the explicit model."""


def _strict_bytes(text: str, encoding: str) -> bytes:
    try:
        return text.encode(encoding)
    except UnicodeEncodeError as exc:
        glyph = text[exc.start]
        raise TransformationError(
            f"Знак {glyph!r} (U+{ord(glyph):04X}) в позиции {exc.start + 1} "
            f"не представлен в {encoding}; автоматической замены нет."
        ) from exc


def decode_nibiru(text: str) -> str:
    """Decode an exact CP437-glyph transcription, preserving CR and LF.

    The ASCII branch subtracts 3; the Cyrillic branch adds 38 (0x26).
    Newlines belong to the transcription layout. Other bytes are rejected.
    """
    output = bytearray()
    for position, byte in enumerate(_strict_bytes(text, "cp437"), start=1):
        if byte in (10, 13):
            output.append(byte)
        elif 0x23 <= byte <= 0x7F:
            output.append(byte - 3)
        elif 0x9A <= byte <= 0xD9:
            output.append(byte + 38)
        else:
            raise TransformationError(
                f"Код CP437 0x{byte:02X} в позиции {position} "
                "вне поддерживаемых диапазонов."
            )
    return output.decode("cp1251")


def encode_nibiru(text: str) -> str:
    """Apply the inverse model; this does not reproduce the original printer.

    Supported output alphabet: ASCII 0x20..0x7C and CP1251 0xC0..0xFF,
    with CR/LF preserved. In particular, Ё/ё are outside this model.
    """
    output = bytearray()
    for position, byte in enumerate(_strict_bytes(text, "cp1251"), start=1):
        if byte in (10, 13):
            output.append(byte)
        elif 0x20 <= byte <= 0x7C:
            output.append(byte + 3)
        elif 0xC0 <= byte <= 0xFF:
            output.append(byte - 38)
        else:
            raise TransformationError(
                f"Код Windows-1251 0x{byte:02X} в позиции {position} "
                "вне поддерживаемых диапазонов."
            )
    return output.decode("cp437")


def analyze_cyrillic_shift(text: str) -> dict:
    """Bound a common integer shift into CP1251 C0..FF, without wraparound.

    This is conditional on every observed non-ASCII byte denoting a Russian
    letter from А..Я/а..я (excluding Ё/ё). It is not a general cipher solver.
    """
    raw = _strict_bytes(text, "cp437")
    non_ascii = [byte for byte in raw if byte >= 0x80]
    if not non_ascii:
        raise TransformationError("Нет не-ASCII знаков для оценки сдвига.")
    for position, byte in enumerate(raw, start=1):
        if byte < 0x80 and byte not in (10, 13) and not 0x23 <= byte <= 0x7F:
            raise TransformationError(
                f"Код ASCII 0x{byte:02X} в позиции {position} "
                "вне поддерживаемого диапазона."
            )
    minimum, maximum = min(non_ascii), max(non_ascii)
    lower, upper = 0xC0 - minimum, 0xFF - maximum
    candidates = list(range(lower, upper + 1))
    first_line = raw.splitlines()[0] if raw.splitlines() else b""
    headers = {}
    for shift in candidates:
        candidate = bytes(
            byte + shift if byte >= 0x80 else byte - 3
            for byte in first_line
        )
        headers[str(shift)] = candidate.decode("cp1251")
    non_layout = [byte for byte in raw if byte not in (10, 13)]
    return {
        "assumption": "all non-ASCII bytes map into CP1251 C0..FF by one integer shift, without wraparound",
        "non_layout_characters": len(non_layout),
        "unique_non_layout_characters": len(set(non_layout)),
        "non_ascii_characters": len(non_ascii),
        "min_non_ascii_byte": f"0x{minimum:02X}",
        "max_non_ascii_byte": f"0x{maximum:02X}",
        "shift_lower_bound": lower,
        "shift_upper_bound": upper,
        "candidate_shifts": candidates,
        "candidate_headers": headers,
    }


def _read_text(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    with Path(path).open("r", encoding="utf-8", newline="") as handle:
        return handle.read()


def _write_text(text: str, path: str | None) -> None:
    if path is None or path == "-":
        sys.stdout.write(text)
    else:
        with Path(path).open("w", encoding="utf-8", newline="") as handle:
            handle.write(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Декодирование транскрипции «послания с Нибиру»."
    )
    parser.add_argument("command", choices=("decode", "encode", "analyze"))
    parser.add_argument("input", help="UTF-8 файл или - для стандартного ввода")
    parser.add_argument("-o", "--output", help="UTF-8 файл; по умолчанию stdout")
    args = parser.parse_args(argv)
    try:
        text = _read_text(args.input)
        if args.command == "decode":
            result = decode_nibiru(text)
        elif args.command == "encode":
            result = encode_nibiru(text)
        else:
            result = json.dumps(
                analyze_cyrillic_shift(text), ensure_ascii=False, indent=2
            ) + "\n"
        _write_text(result, args.output)
    except (TransformationError, OSError, UnicodeError) as exc:
        parser.exit(2, f"Ошибка: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
