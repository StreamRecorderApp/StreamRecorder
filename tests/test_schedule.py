from datetime import time

from core.schedule import in_window, parse_hhmm, schedule_state


def test_parse_hhmm():
    assert parse_hhmm("23:30") == time(23, 30)
    assert parse_hhmm("00:00") == time(0, 0)
    assert parse_hhmm("7:05") == time(7, 5)
    assert parse_hhmm("24:00") is None
    assert parse_hhmm("12:60") is None
    assert parse_hhmm("hola") is None
    assert parse_hhmm("") is None


def test_in_window_same_day():
    assert in_window(time(12), time(9), time(18))
    assert not in_window(time(8, 59), time(9), time(18))
    assert not in_window(time(18), time(9), time(18))  # el fin no entra


def test_in_window_crossing_midnight():
    assert in_window(time(23, 30), time(23), time(8))
    assert in_window(time(3), time(23), time(8))
    assert not in_window(time(12), time(23), time(8))


def test_in_window_equal_is_all_day():
    assert in_window(time(5), time(10), time(10))


def test_schedule_state():
    settings = {"record_schedule_enabled": False}
    assert schedule_state(settings, time(3)) == (True, None)

    settings = {"record_schedule_enabled": True,
                "record_schedule_from": "23:00", "record_schedule_to": "08:00"}
    assert schedule_state(settings, time(2)) == (True, None)
    ok, reason = schedule_state(settings, time(12))
    assert not ok and "23:00" in reason and "08:00" in reason

    # Horas incompletas: no se bloquea la grabación
    broken = {"record_schedule_enabled": True, "record_schedule_from": "x", "record_schedule_to": "08:00"}
    assert schedule_state(broken, time(12)) == (True, None)
