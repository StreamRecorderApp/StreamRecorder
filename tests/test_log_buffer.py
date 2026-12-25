"""Registro en memoria: contadores acumulados, búfer completo y ruido de asyncio (#16)."""
import logging

from core import log_buffer


def test_counters_are_cumulative_after_old_lines_leave_the_buffer():
    log_buffer.reset_for_tests()

    class Sink:
        def write(self, data):
            return len(data)
        def flush(self):
            pass

    tee = log_buffer._Tee(Sink())
    for _ in range(400):
        tee.write("[!] error viejo\n")
    for _ in range(850):
        tee.write("línea normal\n")
    # Los errores antiguos ya salieron de la ventana de 800, pero el acumulado no baja.
    assert len(log_buffer.recent()) == 800
    assert all(lvl != "error" for _, lvl, _ in log_buffer.recent())
    assert log_buffer.error_count() == 400
    assert log_buffer.totals() == (400, 0)
    log_buffer.reset_for_tests()
    assert log_buffer.error_count() == 0
    assert log_buffer.recent() == []


def test_recent_without_limit_returns_the_whole_buffer():
    log_buffer.reset_for_tests()
    class Sink:
        def write(self, data):
            return len(data)
        def flush(self):
            pass
    tee = log_buffer._Tee(Sink())
    for i in range(900):
        tee.write(f"[aviso] aviso {i}\n")
    assert len(log_buffer.recent()) == 800
    assert len(log_buffer.recent(500)) == 500
    assert len(log_buffer.recent(0)) == 800
    assert log_buffer.warn_count() == 900
    assert log_buffer.recent()[-1][2] == "[aviso] aviso 899"
    log_buffer.reset_for_tests()


def test_asyncio_connection_lost_callback_is_filtered_but_real_errors_pass():
    f = log_buffer._AsyncioNoiseFilter()
    noisy = logging.LogRecord(
        "asyncio", logging.ERROR, __file__, 1,
        "Exception in callback _ProactorBasePipeTransport._call_connection_lost(None)",
        (), None,
    )
    real = logging.LogRecord(
        "asyncio", logging.ERROR, __file__, 1,
        "Task exception was never retrieved", (), None,
    )
    assert not f.filter(noisy)
    assert f.filter(real)
