import asyncio
import time
from types import SimpleNamespace

import main
import web_panel as wp
from core.session_manager import SessionManager

KEY = "stripchat::modelo"


def _store(enabled: bool = True):
    return SimpleNamespace(is_enabled=lambda key: enabled)


def test_stop_recording_limpia_estado_de_vigilancia(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    mgr = SessionManager(asyncio.Queue())
    mgr.recording_enabled = True
    mgr.unrecordable[KEY] = "En directo, pero está en privado: no hay emisión pública que grabar"
    mgr.waiting_limit.add(KEY)
    mgr.check_backoff[KEY] = time.time() + 30
    mgr.check_failures[KEY] = 2
    conn = SimpleNamespace(
        unrecordable={"modelo": "En directo, pero está en privado: no hay emisión pública que grabar"},
        viewer_counts={"modelo": 12},
    )
    monkeypatch.setattr(main, "RUNTIME", {"connectors": {"stripchat": conn, "es.amateur": conn}})

    mgr.stop_recording()

    assert mgr.recording_enabled is False
    assert mgr.unrecordable == {}
    assert mgr.waiting_limit == set()
    assert mgr.check_backoff == {}
    assert mgr.check_failures == {}
    assert conn.unrecordable == {}
    assert conn.viewer_counts == {}
    assert mgr.record_stop_event.is_set()


def test_model_state_vigilancia_parada_con_unrecordable_devuelve_en_pausa(monkeypatch):
    monkeypatch.setattr(wp.models_store, "get_store", lambda: _store(True))
    mgr = SessionManager(asyncio.Queue())
    mgr.unrecordable[KEY] = "En directo, pero está en privado: no hay emisión pública que grabar"
    mgr.waiting_limit.add(KEY)

    assert wp._model_state(mgr, KEY, []) == "En pausa"


def test_model_state_pausa_temporal_devuelve_en_pausa_antes_de_no_grabable(monkeypatch):
    monkeypatch.setattr(wp.models_store, "get_store", lambda: _store(True))
    mgr = SessionManager(asyncio.Queue())
    mgr.start_recording()
    mgr.pause_watching(60)
    mgr.unrecordable[KEY] = "En directo, pero está en privado: no hay emisión pública que grabar"

    assert wp._model_state(mgr, KEY, []) == "En pausa"


def test_model_state_vigilancia_encendida_sigue_devolviendo_no_grabable(monkeypatch):
    monkeypatch.setattr(wp.models_store, "get_store", lambda: _store(True))
    mgr = SessionManager(asyncio.Queue())
    mgr.recording_enabled = True
    mgr.unrecordable[KEY] = "En directo, pero está en privado: no hay emisión pública que grabar"

    assert wp._model_state(mgr, KEY, []) == "No grabable"


def test_model_state_vigilancia_encendida_mantiene_en_espera_por_limite(monkeypatch):
    monkeypatch.setattr(wp.models_store, "get_store", lambda: _store(True))
    mgr = SessionManager(asyncio.Queue())
    mgr.recording_enabled = True
    mgr.waiting_limit.add(KEY)

    assert wp._model_state(mgr, KEY, []) == "En espera (límite)"


def test_model_state_mantiene_pausado_y_fuera_del_modo_solo(monkeypatch):
    mgr = SessionManager(asyncio.Queue())
    mgr.recording_enabled = False
    monkeypatch.setattr(wp.models_store, "get_store", lambda: _store(False))
    assert wp._model_state(mgr, KEY, []) == "Pausado"

    monkeypatch.setattr(wp.models_store, "get_store", lambda: _store(True))
    mgr.state.focus_models.add("chaturbate::otro")
    assert wp._model_state(mgr, KEY, []) == "Fuera del modo solo"


def test_parar_vigilancia_deja_modelo_en_pausa_sin_motivo_pegado(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(wp.models_store, "get_store", lambda: _store(True))
    mgr = SessionManager(asyncio.Queue())
    mgr.recording_enabled = True
    mgr.unrecordable[KEY] = "En directo, pero está en privado: no hay emisión pública que grabar"
    assert wp._model_state(mgr, KEY, []) == "No grabable"

    mgr.stop_recording(remember=False)

    assert mgr.unrecordable == {}
    assert wp._model_state(mgr, KEY, []) == "En pausa"
