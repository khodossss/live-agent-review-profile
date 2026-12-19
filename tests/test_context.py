from live_agent_review_profile.context import declaration_lines
from live_agent_review_profile.graph import Node


def _node(start: int, end: int) -> Node:
    return Node("Function", "f", "m::f", "m.ts", start, end, "", False)


def test_declaration_spans_a_multiline_signature() -> None:
    lines = [
        "export function f(",
        "  a: number,",
        "  b: string,",
        "): void {",
        "  return;",
        "}",
    ]
    assert declaration_lines(lines, _node(1, 6)) == (1, 4)


def test_declaration_of_python_and_arrow() -> None:
    assert declaration_lines(["def f(a):", "    return a"], _node(1, 2)) == (1, 1)
    lines = ["const f = (a: number) =>", "  a + 1;"]
    assert declaration_lines(lines, _node(1, 2)) == (1, 1)


def test_declaration_never_passes_the_node() -> None:
    assert declaration_lines(["x", "y", "z"], _node(1, 2)) == (1, 1)
    assert declaration_lines(None, _node(3, 9)) == (3, 3)
