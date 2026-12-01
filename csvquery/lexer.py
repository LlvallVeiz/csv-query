"""Tokenizer for the csv-query SQL subset.

Turns a query string into a flat list of :class:`Token` objects.
Keywords are matched case-insensitively; identifiers keep their
original spelling. String literals use single quotes, with ``''``
as the escape for a literal quote.
"""

from __future__ import annotations

from dataclasses import dataclass

KEYWORDS = {
    "SELECT", "FROM", "WHERE", "GROUP", "BY", "HAVING", "ORDER", "LIMIT",
    "JOIN", "ON", "AS", "AND", "OR", "NOT", "IN", "LIKE", "IS", "NULL",
    "ASC", "DESC", "COUNT", "SUM", "AVG", "MIN", "MAX",
}


class LexError(Exception):
    """Raised when the query text cannot be tokenized."""


@dataclass(frozen=True)
class Token:
    kind: str   # 'IDENT', 'NUMBER', 'STRING', 'OP', 'COMMA', 'DOT',
                # 'STAR', 'LPAREN', 'RPAREN', 'EOF', or a keyword name
    value: object
    pos: int    # character offset in the source, for error messages


def tokenize(source: str) -> list[Token]:
    tokens: list[Token] = []
    i, n = 0, len(source)
    while i < n:
        ch = source[i]
        if ch.isspace():
            i += 1
            continue
        if ch == "-" and i + 1 < n and source[i + 1] == "-":
            # Line comment, runs to end of line.
            while i < n and source[i] != "\n":
                i += 1
            continue
        if ch.isalpha() or ch == "_":
            start = i
            while i < n and (source[i].isalnum() or source[i] in "_"):
                i += 1
            # Path-like continuations: table.column references and
            # filenames such as staff.csv, examples/employees.csv or
            # my-data.csv. A '.' '/' or '-' only joins when followed by
            # another identifier character, so operators and punctuation
            # still terminate the token.
            while (i + 1 < n and source[i] in "./-"
                   and (source[i + 1].isalnum() or source[i + 1] == "_")):
                i += 1
                while i < n and (source[i].isalnum() or source[i] in "_"):
                    i += 1
            word = source[start:i]
            upper = word.upper()
            kind = upper if upper in KEYWORDS else "IDENT"
            tokens.append(Token(kind, word, start))
            continue
        if ch.isdigit() or (ch == "." and i + 1 < n and source[i + 1].isdigit()):
            start = i
            seen_dot = False
            while i < n and (source[i].isdigit() or (source[i] == "." and not seen_dot)):
                if source[i] == ".":
                    seen_dot = True
                i += 1
            text = source[start:i]
            value: int | float = float(text) if seen_dot else int(text)
            tokens.append(Token("NUMBER", value, start))
            continue
        if ch == "'":
            start = i
            i += 1
            chars: list[str] = []
            while True:
                if i >= n:
                    raise LexError(f"unterminated string literal at offset {start}")
                if source[i] == "'":
                    if i + 1 < n and source[i + 1] == "'":
                        chars.append("'")
                        i += 2
                    else:
                        i += 1
                        break
                else:
                    chars.append(source[i])
                    i += 1
            tokens.append(Token("STRING", "".join(chars), start))
            continue
        if ch == '"':
            # Double-quoted identifiers (e.g. "hire date"), kept as-is.
            start = i
            i += 1
            chars = []
            while True:
                if i >= n:
                    raise LexError(f"unterminated quoted identifier at offset {start}")
                if source[i] == '"':
                    i += 1
                    break
                chars.append(source[i])
                i += 1
            tokens.append(Token("IDENT", "".join(chars), start))
            continue
        if ch == "/" and i + 1 < n and (
                source[i + 1].isalnum() or source[i + 1] == "_"
                or source[i + 1] == "."):
            # Absolute path, e.g. /home/user/data/employees.csv.
            start = i
            while i < n and (source[i].isalnum()
                             or source[i] in "_./-"):
                i += 1
            tokens.append(Token("IDENT", source[start:i], start))
            continue
        two = source[i:i + 2]
        if two in ("!=", "<>", "<=", ">="):
            tokens.append(Token("OP", two, i))
            i += 2
            continue
        if ch in "=<>":
            tokens.append(Token("OP", ch, i))
            i += 1
            continue
        if ch == ",":
            tokens.append(Token("COMMA", ",", i))
            i += 1
            continue
        if ch == ".":
            tokens.append(Token("DOT", ".", i))
            i += 1
            continue
        if ch == "*":
            tokens.append(Token("STAR", "*", i))
            i += 1
            continue
        if ch == "(":
            tokens.append(Token("LPAREN", "(", i))
            i += 1
            continue
        if ch == ")":
            tokens.append(Token("RPAREN", ")", i))
            i += 1
            continue
        raise LexError(f"unexpected character {ch!r} at offset {i}")
    tokens.append(Token("EOF", None, n))
    return tokens
