from core.telegram import HELP, handle_command


class FakeQueue:
    def __init__(self, n=0):
        self.n = n

    def qsize(self):
        return self.n


class FakeSession:
    def __init__(self):
        self.recording_enabled = False
        self.active = 0
        self.render_queue = FakeQueue(3)
        self.watching_count = 199
        self.schedule_paused = None

    def active_count(self):
        return self.active

    def start_recording(self):
        self.recording_enabled = True

    def stop_recording(self):
        self.recording_enabled = False


def test_status_and_controls():
    s = FakeSession()
    s.active = 2
    assert "parada" in handle_command("/estado", s)
    assert "2 grabación" in handle_command("/estado", s)

    assert "iniciadas" in handle_command("/grabar", s)
    assert s.recording_enabled
    assert "ya está en marcha" in handle_command("/grabar", s)

    assert "parada" in handle_command("/parar", s)
    assert not s.recording_enabled
    assert "ya estaba parada" in handle_command("/parar", s)

    assert "199 canal" in handle_command("/modelos@StreamRecorderBot", s)
    assert "3 vídeo" in handle_command("/cola", s)


def test_unknown_command_shows_help():
    s = FakeSession()
    assert handle_command("hola", s) == HELP
    assert handle_command("", s) == HELP
