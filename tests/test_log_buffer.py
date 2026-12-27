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
    # Push enough normal lines to evict the old errors from the buffer window.
    for _ in range(log_buffer.MAX_LINES + 50):
        tee.write("línea normal\n")
    # The old errors left the window, but the cumulative counter must not decrease.
    assert len(log_buffer.recent()) == log_buffer.MAX_LINES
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
    total = log_buffer.MAX_LINES + 100
    for i in range(total):
        tee.write(f"[aviso] aviso {i}\n")
    assert len(log_buffer.recent()) == log_buffer.MAX_LINES
    assert len(log_buffer.recent(500)) == 500
    assert len(log_buffer.recent(0)) == log_buffer.MAX_LINES
    assert log_buffer.warn_count() == total
    assert log_buffer.recent()[-1][2] == f"[aviso] aviso {total - 1}"
    log_buffer.reset_for_tests()


def test_english_warn_prefix_is_classified_as_warning():
    assert log_buffer.classify("[warn] session: retrying") == "warn"
    assert log_buffer.classify("[i] Video ready: x.mp4") == "info"
    assert log_buffer.classify("[aviso] aviso en castellano") == "warn"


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
