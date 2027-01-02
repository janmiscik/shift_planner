"""Rozdelené integračné testy – test basic pages."""

from tests.basic_helpers import (
    get,
)


def test_project_starts(client):
    response = get(client, "/")
    assert response.status_code == 200


def test_all_main_pages_load(client):
    for url in ("/", "/employees", "/departments", "/shifts", "/calendar"):
        response = get(client, url)
        assert response.status_code == 200, url


def test_post_without_csrf_token_is_rejected(client):
    response = client.post("/departments/add", data={"name": "Bez tokenu"})

    assert response.status_code == 400
