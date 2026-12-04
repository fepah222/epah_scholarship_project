from pathlib import Path
import re


def test_health_endpoint(client):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.get_json()
    assert data["status"] == "ok"
    assert data["application"] == "Epah Scholarship"
    assert data["database"] == "sqlite"


def test_homepage_loads(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Epah Scholarship" in response.data


def test_public_scholarship_directory_loads(client):
    response = client.get("/scholarships/")
    assert response.status_code == 200


def test_unknown_institution_profile_returns_404_not_server_error(client):
    response = client.get("/institutions/does-not-exist")
    assert response.status_code == 404


def test_all_template_url_for_endpoints_are_registered(app):
    """Catch misspelled Flask endpoint names before they cause runtime BuildErrors."""
    template_root = Path(app.root_path) / "templates"
    endpoint_pattern = re.compile(r"""url_for\(\s*['"]([^'"]+)['"]""")
    registered = set(app.view_functions)
    missing = {}

    for template_path in template_root.rglob("*.html"):
        source = template_path.read_text(encoding="utf-8")
        for endpoint in endpoint_pattern.findall(source):
            if endpoint not in registered:
                missing.setdefault(str(template_path.relative_to(template_root)), set()).add(endpoint)

    assert not missing, f"Templates reference unregistered Flask endpoints: {missing}"
