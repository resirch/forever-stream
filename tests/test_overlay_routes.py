"""Routes, logins, and storage of the overlay server. Run with: python3 -m unittest discover tests"""
import copy
import json
import os
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_data = tempfile.TemporaryDirectory()
os.environ["OVERLAY_DATA_DIR"] = _data.name

from src import custom_layout, overlay_server, profile_config
from src.config import Config

PASSWORD = "test-password"
OPEN_ROUTES = {"/api/auth/login", "/api/auth/logout"}


class ServerTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.layout_file = os.path.join(folder.name, "layout.json")
        for name, value in {
            "WEBUI_PASSWORD": PASSWORD,
            "LAYOUT_FILE": self.layout_file,
            "OVERLAY_DATA_DIR": folder.name,
            "OVERLAY_CONFIG_FILE": os.path.join(folder.name, "profile_config.json"),
            "OVERLAY_UPLOADS_DIR": os.path.join(folder.name, "uploads"),
        }.items():
            patcher = patch.object(Config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        state = copy.deepcopy(overlay_server.overlay_state)
        self.addCleanup(lambda: overlay_server.overlay_state.update(state))
        overlay_server.overlay_state["profile_config"] = profile_config.load_profile_config()
        self.client = overlay_server.app.test_client()

    def login(self):
        response = self.client.post("/api/auth/login", json={"password": PASSWORD})
        self.assertEqual(response.status_code, 200)

    def sent_to_a_new_page(self):
        with patch.object(overlay_server, "emit") as emit:
            overlay_server.handle_connect()
        return dict(call.args for call in emit.call_args_list)

    def write_layout(self, layout):
        with open(self.layout_file, "w", encoding="utf-8") as handle:
            handle.write(layout if isinstance(layout, str) else json.dumps(layout))


class LoginTests(ServerTestCase):
    def test_every_changing_route_needs_the_login(self):
        checked = []
        for rule in overlay_server.app.url_map.iter_rules():
            for method in rule.methods - {"GET", "HEAD", "OPTIONS"}:
                if rule.rule in OPEN_ROUTES:
                    continue
                url = re.sub(r"<[^>]+>", "x", rule.rule)
                response = self.client.open(url, method=method, json={"elements": {}})
                self.assertEqual(response.status_code, 401, f"{method} {url}")
                checked.append(f"{method} {url}")
        for route in ("POST /api/layout", "PUT /api/layout", "POST /api/layout/reset", "POST /api/config"):
            self.assertIn(route, checked)
        self.assertEqual(os.listdir(self.folder), ["uploads"])

    def test_wrong_password_and_logout(self):
        self.assertEqual(self.client.post("/api/auth/login", json={"password": "no"}).status_code, 401)
        self.login()
        self.assertEqual(self.client.post("/api/layout/reset").status_code, 200)
        self.client.post("/api/auth/logout")
        self.assertEqual(self.client.post("/api/layout/reset").status_code, 401)

    def test_without_a_password_the_editor_stays_open(self):
        with patch.object(Config, "WEBUI_PASSWORD", ""):
            self.assertEqual(self.client.post("/api/layout/reset").status_code, 200)


class PageTests(ServerTestCase):
    def test_pages_and_old_addresses(self):
        for url in ("/", "/admin", "/overlays/layout-engine.js", "/overlays/overlay.js", "/assets/sound.mp3"):
            with self.client.get(url) as response:
                self.assertEqual(response.status_code, 200, url)
        for url in ("/editor", "/webui", "/studio", "/customize"):
            self.assertEqual(self.client.get(url).headers["Location"], "/admin", url)


class CustomLayoutTests(ServerTestCase):
    def test_existing_layout_file_works_without_edits(self):
        layout = custom_layout.default_layout()
        layout["elements"]["clock"].update(x=1234, y=56, anchor="top-left", fontSize=41.5)
        layout["elements"]["recent-viewers"]["visible"] = False
        layout["text"]["notification"] = "example text"
        layout["settings"]["timezone"] = "Europe/Paris"
        self.write_layout(layout)
        self.assertEqual(self.client.get("/api/layout").get_json(), layout)

    def test_default_without_a_layout_file(self):
        self.assertEqual(self.client.get("/api/layout").get_json(), custom_layout.default_layout())
        self.assertFalse(os.path.exists(self.layout_file))

    def test_damaged_file_shows_the_default_and_is_kept(self):
        self.write_layout('{"elements": ')
        with self.assertLogs("src.custom_layout", "ERROR"):
            self.assertEqual(self.client.get("/api/layout").get_json(), custom_layout.default_layout())
        with open(self.layout_file, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), '{"elements": ')

    def test_save_is_stored_and_sent_to_the_stream(self):
        self.login()
        layout = custom_layout.default_layout()
        layout["elements"]["greeting"]["x"] = 700
        with patch.object(overlay_server.socketio, "emit") as emit:
            self.assertEqual(self.client.post("/api/layout", json=layout).get_json()["layout"], layout)
        emit.assert_called_once_with("layout_update", layout)
        self.assertEqual(self.sent_to_a_new_page()["layout_update"], layout)
        with open(self.layout_file, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle), layout)

    def test_values_the_overlay_cannot_use_are_replaced(self):
        default = custom_layout.default_layout()
        layout = copy.deepcopy(default)
        layout["elements"]["clock"].update(
            x="left", y=99999, anchor="middle", color="red;background:url(//x)", padding="1px;top:0", fontWeight="700"
        )
        layout["elements"]["unknown"] = {"x": 1}
        layout["text"]["notification"] = 5
        clean = custom_layout.sanitize_layout(layout)
        expected = {**default["elements"]["clock"], "y": 1080, "fontWeight": "700"}
        self.assertEqual(clean["elements"]["clock"], expected)
        self.assertNotIn("unknown", clean["elements"])
        self.assertEqual(clean["text"], default["text"])

    def test_invalid_requests(self):
        self.login()
        for body in ({}, [], {"elements": []}, "text"):
            self.assertEqual(self.client.post("/api/layout", json=body).status_code, 400)
        self.assertFalse(os.path.exists(self.layout_file))


class SettingsTests(ServerTestCase):
    def test_settings_saved_before_styles_existed_keep_their_look(self):
        old = profile_config.build_default_config()
        for key in ("style", "customBanner"):
            del old[key]
        old["card"].update(enabled=True, offlineTitle="example title")
        old["layout"].update(topBar=False, bottomBar=False)
        with open(Config.OVERLAY_CONFIG_FILE, "w", encoding="utf-8") as handle:
            json.dump(old, handle)
        self.assertEqual(profile_config.load_profile_config(), {**old, "style": "screen", "customBanner": False})

    def test_style_is_saved_and_checked(self):
        self.login()
        for sent, stored in (("custom", "custom"), ("nonsense", "screen")):
            response = self.client.post("/api/config", json={"style": sent, "customBanner": True})
            self.assertEqual(response.get_json()["config"]["style"], stored)
            self.assertIs(self.client.get("/api/config").get_json()["customBanner"], True)

    def test_ping_timer_tells_new_pages_when_it_ends(self):
        self.login()
        self.client.post("/api/test/ping", json={"seconds": 60})
        event = self.sent_to_a_new_page()["ping_timer_start"]
        self.assertEqual(event["ends_at"], overlay_server.overlay_state["ping_timer_ends_at"])


if __name__ == "__main__":
    unittest.main()
