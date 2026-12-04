"""
SQL Syntax and Expression Validator.
Rule V11: Every transformation rule parses as SQL.
Checks parenthesis balancing, quoting, and syntax structure.
"""

import re
from typing import Tuple, Optional


def check_sql_expression_syntax(rule_str: str) -> Tuple[bool, Optional[str]]:
    """
    Validates whether a transformation rule expression is syntactically sound.
    Returns (is_valid, error_message).
    """
    rule = rule_str.strip()
    if not rule:
        return False, "Transformation rule is empty."

    # Standard recognized keywords / pseudo-SQL macros
    if rule.lower() == "copy as is":
        return True, None
    if rule.startswith("${") and rule.endswith("}"):
        return True, None

    # Check parenthesis balance
    stack = []
    for idx, char in enumerate(rule):
        if char == "(":
            stack.append((char, idx))
        elif char == ")":
            if not stack:
                return False, f"SQL does not parse: Unexpected closing ')' at col {idx + 1}."
            stack.pop()

    if stack:
        first_unclosed = stack[0][1] + 1
        return False, f"SQL does not parse: Expecting ')' to balance '(' at col {first_unclosed}."

    # Check string literal quote balance (ignoring escaped quotes)
    single_quotes = [m.start() for m in re.finditer(r"(?<!\\)'", rule)]
    if len(single_quotes) % 2 != 0:
        return False, "SQL does not parse: Unterminated single quote in string literal."

    # Check CASE statement matching
    tokens = re.findall(r"\b(CASE|END)\b", rule, re.IGNORECASE)
    case_depth = 0
    for tok in tokens:
        if tok.upper() == "CASE":
            case_depth += 1
        elif tok.upper() == "END":
            case_depth -= 1
            if case_depth < 0:
                return False, "SQL does not parse: 'END' without matching 'CASE'."
    if case_depth > 0:
        return False, "SQL does not parse: 'CASE' statement missing closing 'END'."

    return True, None
