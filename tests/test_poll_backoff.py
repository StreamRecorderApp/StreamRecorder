import asyncio

from main import offline_backoff


def test_offline_backoff_crece_y_se_capa():
    assert offline_backoff(30, 1) == 30
    assert offline_backoff(30, 2) == 60
    assert offline_backoff(30, 3) == 120
    assert offline_backoff(30, 4) == 240
    assert offline_backoff(30, 5) == 300
    assert offline_backoff(30, 20) == 300
    assert offline_backoff(5, 1) == 30  # nunca menos de 30 s
