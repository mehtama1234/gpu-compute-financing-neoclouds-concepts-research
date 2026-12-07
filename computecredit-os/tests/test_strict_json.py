import pytest

from packages.reviewer.strict_json import loads


def test_loads_accepts_ordinary_json():
    assert loads('{"a":1,"b":[true,null,"text"]}') == {
        "a": 1,
        "b": [True, None, "text"],
    }


@pytest.mark.parametrize(
    "raw",
    [
        '{"role":"officer","role":"admin"}',
        '{"nested":{"amount":10,"amount":1000}}',
        '{"amount":NaN}',
        '{"amount":Infinity}',
        '{"amount":-Infinity}',
    ],
)
def test_loads_rejects_ambiguous_or_nonstandard_json(raw):
    with pytest.raises(ValueError):
        loads(raw)
