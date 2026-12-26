"""A browser as the share link's tests use one: signed in as somebody, or nobody's; from this computer or from ``address``."""
from annzarro.server import csrf
from annzarro.tests.server.admin_helpers import login


class Browser:
    def __init__(self, app, user=None, address="127.0.0.1"):
        self.app, self.address = app, address
        self.client = login(app, user) if user else app.test_client()

    def get(self, path, **kw):
        return self.client.get(path, environ_overrides={"REMOTE_ADDR": self.address}, **kw)

    def post(self, path, body=None, headers=None, **kw):
        return self.client.post(path, json=body, headers={"Origin": "http://" + (headers or {}).get("Host", "localhost"), **(headers or {})},
                                environ_overrides={"REMOTE_ADDR": self.address}, **kw)

    def sign_in(self, user, password="correct horse battery"):
        self.client.set_cookie(csrf.LOGIN_COOKIE, "nonce")
        with self.app.test_request_context():
            field = csrf.login_field("nonce")
        return self.client.post("/login", data={"username": user, "password": password, csrf.LOGIN_FIELD: field}, headers={"Origin": "http://localhost"})
