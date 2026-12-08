import logging
from types import SimpleNamespace

from requests import RequestException

from dao.prog.day_ahead import DaCalc


class _Calc:
    _text_max_length = DaCalc._text_max_length

    def __init__(self, attributes=None, fail=False):
        self.attributes = attributes
        self.fail = fail

    def get_state(self, entity_id):
        if self.fail:
            raise RequestException("connection lost")
        return SimpleNamespace(state="", attributes=self.attributes)


def test_reads_the_max_attribute():
    assert _Calc({"max": 100})._text_max_length("input_text.schedule") == 100


def test_without_max_attribute_uses_the_default():
    assert _Calc({})._text_max_length("input_text.schedule") == 255
    assert _Calc(None)._text_max_length("input_text.schedule") == 255


def test_failed_read_warns_and_uses_the_default(caplog):
    with caplog.at_level(logging.WARNING):
        assert _Calc(fail=True)._text_max_length("input_text.schedule") == 255
    assert "input_text.schedule" in caplog.text


def test_unparsable_max_uses_the_default():
    assert _Calc({"max": "lots"})._text_max_length("input_text.schedule") == 255
