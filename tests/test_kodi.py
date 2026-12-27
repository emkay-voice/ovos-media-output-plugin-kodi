"""Against a pretend Kodi that speaks JSON-RPC over HTTP, as the real one does."""
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from ovos_phal_plugin_media_output import OutputError

from ovos_media_output_plugin_kodi import KodiOutputs, addresses, clock


class PretendKodi:
    def __init__(self, user=""):
        self.pvr, self.seen = True, 0
        self.asked, self.playing, self.speed, self.volume, self.user = [], None, 0, 50, user
        kodi = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                wanted = "Basic " + base64.b64encode(f"{kodi.user}:pw".encode()).decode()
                ok = not kodi.user or self.headers.get("Authorization") == wanted
                self.send_response(200 if ok else 401)
                self.end_headers()
                if ok:
                    self.wfile.write(json.dumps({"id": body["id"], "jsonrpc": "2.0", **kodi.answer(body["method"], body["params"])}).encode())

            def log_message(self, *a):
                pass
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.host = f"127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, method, params):
        self.asked.append((method, params))
        if method == "Application.GetProperties":
            return {"result": {"volume": self.volume, "name": "Kodi"}}
        if method == "XBMC.GetInfoLabels":
            return {"result": {"System.FriendlyName": "LibreELEC"}}
        if method == "Player.GetActivePlayers":
            return {"result": [{"playerid": 0, "type": "audio"}, {"playerid": 1, "type": "video"}] if self.playing else []}
        if method == "Player.GetProperties":
            return {"result": {"speed": self.speed}}
        if method == "Player.GetItem":
            return {"result": {"item": {"title": "Film", "artist": ["Someone"], "album": ""}}}
        if method == "PVR.GetChannels":
            if not self.pvr:
                return {"error": {"code": -32100, "message": "Failed to execute method."}}       # as Kodi says without one
            return {"result": {"channels": [
                {"channelid": 1, "label": "DR1", "channelnumber": 1, "broadcastnow": {
                    "title": "TV Avisen", "starttime": "2026-12-27 16:16:13", "endtime": "2026-12-27 17:16:13"}, "broadcastnext": None},
                {"channelid": 3, "label": "DR2", "channelnumber": 2}]}}
        if method == "VideoLibrary.GetMovies":
            return {"result": {"movies": [{"movieid": 7, "label": "Midt om natten", "year": 1984}]}}
        if method == "VideoLibrary.GetTVShows":
            return {"result": {"limits": {"total": 1}, "tvshows": [{"tvshowid": 2, "label": "Matador", "year": 0}]}}
        if method == "VideoLibrary.GetEpisodes":
            return {"result": {"episodes": [{"episodeid": 9, "season": 0, "playcount": 0}, {"episodeid": 10, "season": 1, "playcount": 1},
                                            {"episodeid": 11, "season": 1, "playcount": self.seen}]}}
        if method == "Player.Open" and "file" in params["item"]:
            if "bad" in params["item"]["file"]:
                return {"error": {"code": -32602, "message": "Invalid params."}}
            self.playing, self.speed = params["item"]["file"], 1
        elif method == "Player.Open":
            self.playing, self.speed = params["item"], 1
        if method == "Player.PlayPause":
            self.speed = int(params["play"])
        if method == "Player.Stop":
            self.playing = None
        if method == "Application.SetVolume":
            self.volume = params["volume"]
        return {"result": "OK"}


@pytest.fixture
def kodi():
    k = PretendKodi()
    yield k
    k.server.shutdown()


def outputs(kodi, **config):
    out = KodiOutputs({"hosts": kodi.host, **config}, poll=False)
    out.refresh()
    return out


def test_addresses():
    assert addresses("192.168.1.30, http://kodi.local:8081/x;10.0.0.2") == ["192.168.1.30:8080", "kodi.local:8081", "10.0.0.2:8080"]
    assert addresses("a b@c") == ["a:8080"] and addresses(None) == []
    assert clock(3725.9) == {"hours": 1, "minutes": 2, "seconds": 5}


def test_a_film_from_the_middle_paused_and_stopped(kodi):
    out = outputs(kodi)
    assert out.outputs() == [{"id": kodi.host, "name": "LibreELEC", "state": "idle", "volume": 0.5, "video": True}]
    out.play(kodi.host, "https://example.org/a.mp4", {"title": "Film", "start": 90, "video": True})
    assert ("Player.Open", {"item": {"file": "https://example.org/a.mp4"}, "options": {"resume": {"hours": 0, "minutes": 1, "seconds": 30}}}) in kodi.asked
    out.control(kodi.host, "pause")
    assert kodi.asked[-1] == ("Player.PlayPause", {"playerid": 1, "play": False})
    assert out.state(kodi.host) == {"state": "paused", "volume": 0.5, "title": "Film", "artist": "Someone", "album": ""}
    out.control(kodi.host, "resume")
    out.control(kodi.host, "stop")
    assert kodi.playing is None
    out.control(kodi.host, "stop")                            # already stopped: that is fine
    with pytest.raises(OutputError):
        out.control(kodi.host, "pause")
    out.set_volume(kodi.host, 0.25)
    assert kodi.volume == 25


def test_what_goes_wrong_is_said(kodi):
    out = outputs(kodi)
    with pytest.raises(OutputError) as e:
        out.play(kodi.host, "https://example.org/bad", {})
    assert e.value.code == "failed"
    with pytest.raises(OutputError) as e:
        out.play("10.0.0.1:8080", "https://example.org/a.mp4", {})
    assert e.value.code == "not_found"


def test_it_is_off(kodi):
    out = outputs(kodi)
    out.config["hosts"] = "127.0.0.1:9"
    changed = []
    out.on_changed = lambda: changed.append(1)
    out.refresh()
    assert out.outputs()[0]["state"] == "unavailable" and not out.status()["ok"] and changed


def test_a_password():
    k = PretendKodi(user="kodi")
    assert not outputs(k).status()["ok"]
    assert outputs(k, user="kodi", password="pw").status()["ok"]
    k.server.shutdown()


def test_no_kodis_is_no_fault():
    assert KodiOutputs({}, poll=False).status()["ok"]


def test_its_own_channels_films_and_series(kodi):
    out = outputs(kodi)
    assert out.channels(kodi.host) == [
        {"id": "channel:1", "name": "DR1", "number": 1, "now": {"title": "TV Avisen", "start": 1798388173, "end": 1798391773}},
        {"id": "channel:3", "name": "DR2", "number": 2}]
    assert out.library(kodi.host) == [{"id": "film:7", "title": "Midt om natten", "kind": "film", "year": 1984},
                                      {"id": "series:2", "title": "Matador", "kind": "series", "year": None}]
    for item, opened in (("channel:3", {"item": {"channelid": 3}}), ("film:7", {"item": {"movieid": 7}, "options": {"resume": True}}),
                         ("series:2", {"item": {"episodeid": 11}, "options": {"resume": True}})):         # the first not seen
        out.play_item(kodi.host, item, {})
        assert kodi.asked[-1] == ("Player.Open", opened)
    kodi.seen = 1                                             # all seen: from the first, and no specials
    out.play_item(kodi.host, "series:2", {})
    assert kodi.asked[-1][1]["item"] == {"episodeid": 10}
    with pytest.raises(OutputError):
        out.play_item(kodi.host, "file:/etc/passwd", {})


def test_they_are_not_asked_for_every_time(kodi):
    out = outputs(kodi)
    out.refresh()
    assert [m for m, _ in kodi.asked].count("VideoLibrary.GetMovies") == 1


def test_without_a_tuner(kodi):
    kodi.pvr = False
    out = outputs(kodi)
    assert out.channels(kodi.host) == [] and out.library(kodi.host) and out.status()["ok"]
