import json

from core import webhooks


def test_plantilla_por_defecto_es_la_de_discord():
    body = webhooks.render_body("", {"title": "En directo", "message": "hola"})
    assert json.loads(body) == {"content": "En directo: hola"}


def test_escapa_comillas_y_saltos_de_linea():
    body = webhooks.render_body('{"content": "{message}"}',
                                {"message": 'dijo "hola"\nnueva línea'})
    assert json.loads(body)["content"] == 'dijo "hola"\nnueva línea'


def test_los_marcadores_desconocidos_se_quedan():
    body = webhooks.render_body('{"content": "{title} {otro}"}', {"title": "x"})
    assert json.loads(body)["content"] == "x {otro}"


def test_target_de_modelo_da_plataforma_y_modelo():
    values = webhooks._values("En directo", "x", "model:Chaturbate::Ana")
    assert values["platform"] == "Chaturbate"
    assert values["model"] == "Ana"
    assert values["target"] == "model:Chaturbate::Ana"


def test_target_de_vista_no_inventa_modelo():
    values = webhooks._values("Vídeo listo", "x", "view:render")
    assert values["model"] == ""
    assert values["platform"] == ""
