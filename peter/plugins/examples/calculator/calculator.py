"""calculator — sample plugin for the Peter plugin system.

SAMPLE ONLY: this plugin exists to demonstrate a pure-computation
plugin (no filesystem, no network, no shell) and to serve as a test
fixture. It is not a shipped Peter feature.

``calculate`` evaluates arithmetic with :mod:`ast` — never ``eval``:
only numbers, the operators ``+ - * / // % **``, parentheses, unary
``+``/``-`` and the functions ``sqrt`` / ``abs`` / ``floor`` /
``ceil`` / ``round`` are allowed. Anything else (names, attribute
access, calls to other functions, statements) is refused with an
error result, never executed.
"""

import ast
import math

_MAX_EXPRESSION_LEN = 200

_ALLOWED_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv,
                   ast.Mod, ast.Pow)
_ALLOWED_UNARYOPS = (ast.UAdd, ast.USub)
_ALLOWED_FUNCS = {
    "sqrt": math.sqrt,
    "abs": abs,
    "floor": math.floor,
    "ceil": math.ceil,
    "round": round,
}
_ALLOWED_CONSTS = {"pi": math.pi, "e": math.e}

_TEMPERATURE_UNITS = ("celsius", "fahrenheit", "kelvin")


def _eval(node):
    """Evaluate one AST node; raises ValueError on anything disallowed."""
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("only numbers are allowed")
        return node.value
    if isinstance(node, ast.Name):
        if node.id in _ALLOWED_CONSTS:
            return _ALLOWED_CONSTS[node.id]
        raise ValueError(f"unknown name {node.id!r} — only pi and e are allowed")
    if isinstance(node, ast.BinOp):
        if not isinstance(node.op, _ALLOWED_BINOPS):
            raise ValueError(f"operator {type(node.op).__name__} is not allowed")
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.FloorDiv):
            return left // right
        if isinstance(node.op, ast.Mod):
            return left % right
        return left ** right
    if isinstance(node, ast.UnaryOp):
        if not isinstance(node.op, _ALLOWED_UNARYOPS):
            raise ValueError(f"operator {type(node.op).__name__} is not allowed")
        value = _eval(node.operand)
        return +value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_FUNCS:
            raise ValueError("only sqrt/abs/floor/ceil/round calls are allowed")
        if node.keywords:
            raise ValueError("keyword arguments are not allowed")
        func = _ALLOWED_FUNCS[node.func.id]
        return func(*[_eval(arg) for arg in node.args])
    raise ValueError(f"expression part {type(node).__name__} is not allowed")


def calculate_expression(expression):
    """Evaluate *expression* safely; returns (ok, value-or-error)."""
    if not isinstance(expression, str) or not expression.strip():
        return False, "pass an arithmetic expression as {\"expression\": \"...\"}"
    if len(expression) > _MAX_EXPRESSION_LEN:
        return False, f"expression over the {_MAX_EXPRESSION_LEN}-character limit"
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError:
        return False, f"not a valid arithmetic expression: {expression!r}"
    try:
        value = _eval(tree)
    except (ValueError, ZeroDivisionError, OverflowError) as exc:
        return False, str(exc)
    if isinstance(value, float) and not math.isfinite(value):
        return False, "result is not a finite number"
    return True, value


def convert_temperature(value, from_unit, to_unit):
    """Convert *value* between celsius/fahrenheit/kelvin."""
    if from_unit not in _TEMPERATURE_UNITS or to_unit not in _TEMPERATURE_UNITS:
        return False, f"units must be one of {', '.join(_TEMPERATURE_UNITS)}"
    if from_unit == "celsius":
        celsius = value
    elif from_unit == "fahrenheit":
        celsius = (value - 32) * 5 / 9
    else:
        celsius = value - 273.15
    if to_unit == "celsius":
        result = celsius
    elif to_unit == "fahrenheit":
        result = celsius * 9 / 5 + 32
    else:
        result = celsius + 273.15
    return True, result


def register(api):
    """Register the sample's two tools. ``api`` is a PluginAPI."""

    @api.tool("calculate", "Evaluate an arithmetic expression safely.")
    def calculate(args):
        ok, value = calculate_expression(args.get("expression"))
        if not ok:
            return {"error": value}
        return {"expression": args.get("expression"), "result": value}

    @api.tool("convert_temperature", "Convert a temperature between units.")
    def convert_temperature_tool(args):
        try:
            value = float(args.get("value"))
        except (TypeError, ValueError):
            return {"error": "pass a number as {\"value\": N}"}
        from_unit = str(args.get("from", "")).lower()
        to_unit = str(args.get("to", "")).lower()
        ok, result = convert_temperature(value, from_unit, to_unit)
        if not ok:
            return {"error": result}
        return {"value": value, "from": from_unit, "to": to_unit, "result": result}
