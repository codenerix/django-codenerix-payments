"""Verifysign answers as it always did, to signed-in users only."""

import json

from django.urls import reverse


def test_verify_sign_answers_json(admin_client) -> None:
    response = admin_client.get(reverse("verify_sign"))
    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"
    assert json.loads(response.content) == {"hola": "OK"}


def test_verify_sign_needs_a_signed_in_user(client) -> None:
    response = client.get(reverse("verify_sign"))
    assert response.status_code == 302
