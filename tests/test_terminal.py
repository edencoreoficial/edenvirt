import pytest

pytest.importorskip("pyte")

from edenvirt.gui.terminal import Terminal  # noqa: E402


def test_text_cursor_and_crlf():
    term = Terminal(20, 5)
    term.feed(b"ola\r\nmundo")
    assert term.lines()[:2] == ["ola", "mundo"]
    assert term.cursor() == (5, 1)


def test_newline_alone_returns_to_column_zero():
    term = Terminal(20, 5)
    term.feed(b"a\nb")
    assert term.lines()[:2] == ["a", "b"]


def test_escape_sequences_move_and_clear():
    term = Terminal(20, 5)
    term.feed(b"xxxxx\x1b[1;1H\x1b[2Kok\x1b[3;4Hz")
    assert term.lines()[0] == "ok"
    assert term.lines()[2] == "   z"
    assert term.cursor() == (4, 2)


def test_scrollback_keeps_lines_that_left_the_screen():
    term = Terminal(10, 3, scrollback=50)
    for i in range(8):
        term.feed(f"l{i}\r\n".encode())
    lines = term.lines()
    assert lines[0] == "l0" and "l7" in lines
    assert term.history_length() > 0
    assert term.cursor()[1] == term.history_length() + 3 - 1


def test_scrollback_is_bounded():
    term = Terminal(10, 3, scrollback=10)
    for i in range(100):
        term.feed(f"l{i}\r\n".encode())
    assert term.history_length() <= 10 * 3  # pyte descarta em blocos


def test_unknown_sequences_and_utf8_do_not_raise():
    term = Terminal(20, 5)
    term.feed(b"\x1b[=3h\x1b[?9999hcaf\xc3")
    term.feed(b"\xa9 \xe2\x94\x80\xff\xfe!")
    assert term.lines()[0].startswith("café")


def test_uefi_mode_sequence_is_dropped_even_when_split():
    term = Terminal(20, 5)
    term.feed(b"\x1b[=3hAB\x1b[=")
    term.feed(b"3h\x1b")
    term.feed(b"[2;1HCD")
    assert term.lines()[0] == "AB"
    assert term.lines()[1] == "CD"
