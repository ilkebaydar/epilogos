"""Steps shared by several feature files."""

from pytest_bdd import parsers, then


@then(parsers.parse('the system answers "{answer}"'))
def system_answers(ctx: dict, answer: str) -> None:
    expected = int(answer.split()[0])
    assert ctx["response"].status_code == expected, ctx["response"].text
