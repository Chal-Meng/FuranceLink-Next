import pytest

from interface_kit.json_io import StrictJSONError, loads_strict


@pytest.mark.parametrize("raw", ["1e400", "-1e400", '{"x":1e400}'])
def test_overflow_is_rejected(raw):
    with pytest.raises(StrictJSONError):
        loads_strict(raw)


def test_utf16_and_invalid_utf8_are_rejected():
    with pytest.raises(StrictJSONError):
        loads_strict('{"x":1}'.encode("utf-16"))
    with pytest.raises(StrictJSONError):
        loads_strict(b'{"x":"\xff"}')
