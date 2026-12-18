"""Helpers for the account and discussion browser tests.

Everything here talks to the real application. People are created through the real sign-up endpoint (or the
real command-line tool for staff). The names and addresses are invented and use example.org, which cannot
receive mail; the database they go into is thrown away after the run.
"""
import subprocess
import sys
import uuid

import httpx

PASSWORD = "Violet-Harbor-Lantern-42"  # a throw-away test password; it protects nothing real


def unique(prefix):
    return f"{prefix} {uuid.uuid4().hex[:6]}"


class Member:
    """One person's own cookie jar and CSRF token, speaking to the API without a browser."""

    def __init__(self, site, name, email, password=PASSWORD):
        self.site, self.name, self.email, self.password = site, name, email, password
        self.client = httpx.Client(base_url=site.url + "/api", timeout=20)
        self.csrf = None

    def _headers(self):
        return {"X-CSRF-Token": self.csrf} if self.csrf else {}

    def request(self, method, path, **kwargs):
        response = self.client.request(method, path, headers=self._headers(), **kwargs)
        if response.headers.get("content-type", "").startswith("application/json") and "csrf_token" in response.text:
            data = response.json()
            if isinstance(data, dict) and data.get("csrf_token"):
                self.csrf = data["csrf_token"]
        return response

    def post(self, path, json=None):
        return self.request("POST", path, json=json if json is not None else {})

    def put(self, path, json=None):
        return self.request("PUT", path, json=json)

    def get(self, path, **params):
        return self.request("GET", path, params=params)

    def delete(self, path):
        return self.request("DELETE", path)

    def sign_in(self):
        response = self.post("/auth/login", {"email": self.email, "password": self.password})
        assert response.status_code == 200, response.text
        return self

    def write_post(self, title, content, category="questions", country=None, confirm=False):
        response = self.post("/community/posts", {"title": title, "content": content, "category": category, "country": country, "confirm": confirm})
        assert response.status_code == 201, response.text
        return response.json()["post"]

    def write_comment(self, post_id, content, parent_id=None):
        response = self.post(f"/community/posts/{post_id}/comments", {"content": content, "parent_id": parent_id, "confirm": False})
        assert response.status_code == 201, response.text
        return response.json()["comment"]


class Site:
    def __init__(self, url, env, backend):
        self.url, self.env, self.backend = url, env, backend

    def member(self, prefix="Reader"):
        name = unique(prefix)
        email = f"{name.lower().replace(' ', '.')}@example.org"
        person = Member(self, name, email)
        response = person.post("/auth/register", {"email": email, "password": PASSWORD, "display_name": name, "accept_terms": True})
        assert response.status_code == 201, response.text
        return person

    def staff(self, role="moderator"):
        """A moderator or administrator, made with the same command-line tool a site owner would use."""
        name = unique("Reviewer" if role == "moderator" else "Steward")
        email = f"{name.lower().replace(' ', '.')}@example.org"
        env = {**self.env, "GA_NEW_PASSWORD": PASSWORD}
        done = subprocess.run([sys.executable, "-m", "app.cli", "create-staff", "--email", email, "--name", name, "--role", role],
                              cwd=self.backend, env=env, capture_output=True, text=True)
        assert done.returncode == 0, done.stdout + done.stderr
        return Member(self, name, email).sign_in()

    def link(self, page_name):
        return f"{self.url}/{page_name}"


# ---- what people do in the browser ---------------------------------------------------------------------
def sign_in_with_the_form(page, site, person, next_page=None):
    address = site.link("login.html") + (f"?next={next_page}" if next_page else "")
    page.goto(address)
    page.get_by_label("Email address").fill(person.email)
    page.get_by_label("Password", exact=True).fill(person.password)
    page.get_by_role("button", name="Sign in").click()
