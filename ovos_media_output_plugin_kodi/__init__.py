"""Kodi as one of the house's screens (ovos-PHAL-plugin-media-output).

A Kodi on the network – LibreELEC and OSMC on a Raspberry Pi, CoreELEC, a PC, an
Android TV box – plays the address it is given, asked with its own JSON-RPC over
HTTP. In Kodi: Settings → Services → Control → Allow remote control via HTTP.
Those that announce themselves (zeroconf) are found; others are given by address.

Configuration (the manager's "plugins": {"kodi": {...}}):

    "hosts": "192.168.1.30:8080, 192.168.1.31"   # Kodis that aren't found by themselves
    "user": "kodi", "password": "..."            # the same for all of them
"""
from __future__ import annotations

import re
import threading
from typing import Any, Optional

import requests
from ovos_phal_plugin_media_output import OutputError, OutputPlugin
from ovos_utils.log import LOG

PORT = 8080
SERVICE = "_xbmc-jsonrpc-h._tcp.local."
POLL_SECONDS = 15
#: Kodi is on the same network: it answers at once, or it is off
TIMEOUT = 4


def addresses(text: Any) -> list[str]:
    """"192.168.1.30, kodi.local:8081" as host:port."""
    found = []
    for part in re.split(r"[\s,;]+", str(text or "")):
        part = re.sub(r"^https?://", "", part).split("/")[0]
        if re.fullmatch(r"[\w.-]+(:\d{1,5})?", part):
            found.append(part if ":" in part else f"{part}:{PORT}")
    return list(dict.fromkeys(found))


def clock(seconds: float) -> dict[str, int]:
    seconds = int(seconds)
    return {"hours": seconds // 3600, "minutes": seconds // 60 % 60, "seconds": seconds % 60}


class KodiOutputs(OutputPlugin):
    name = "kodi"
    display_name = "Kodi"

    def __init__(self, config: Optional[dict] = None, bus=None, poll: bool = True):
        super().__init__(config, bus)
        self.lock = threading.Lock()
        self.found: dict[str, str] = {}           # host:port -> name, from the network
        self.kodis: dict[str, dict[str, Any]] = {}  # host:port -> {"name", "state", "volume"}
        self.stopping = threading.Event()
        self.zconf = None
        if poll:
            self._discover()
            threading.Thread(target=self._poll_loop, name="kodi-outputs", daemon=True).start()

    # ---- finding them ------------------------------------------------------------
    def _discover(self) -> None:
        try:
            from zeroconf import ServiceBrowser, Zeroconf
            self.zconf = Zeroconf()
            ServiceBrowser(self.zconf, SERVICE, handlers=[self._service])
        except Exception as e:  # noqa: BLE001 - no zeroconf, no network: the addresses given still work
            LOG.info(f"kodi: not looking on the network: {e}")

    def _service(self, zeroconf, service_type, name, state_change) -> None:
        if getattr(state_change, "name", "") == "Removed":
            return                                # it is asked anyway, and shown as unavailable
        info = zeroconf.get_service_info(service_type, name, timeout=3000)
        address = next(iter(info.parsed_addresses()), None) if info else None
        if address and ":" not in address:
            with self.lock:
                self.found[f"{address}:{info.port or PORT}"] = name.removesuffix("." + service_type)

    def _hosts(self) -> dict[str, str]:
        with self.lock:
            return {**dict.fromkeys(addresses(self.config.get("hosts")), ""), **self.found}

    def _poll_loop(self) -> None:
        while not self.stopping.is_set():
            try:
                self.refresh()
            except Exception as e:  # noqa: BLE001
                LOG.debug(f"kodi: {e}")
            self.stopping.wait(POLL_SECONDS)

    def refresh(self) -> None:
        now = {}
        for host, name in self._hosts().items():
            before = self.kodis.get(host) or {}
            try:
                about = self.ask(host, "Application.GetProperties", {"properties": ["name", "volume"]})
                label = name or before.get("name") or \
                    (self.ask(host, "XBMC.GetInfoLabels", {"labels": ["System.FriendlyName"]}) or {}).get("System.FriendlyName") or "Kodi"
                now[host] = {"name": label, "state": self._doing(host)[0], "volume": round((about.get("volume") or 0) / 100, 2)}
            except OutputError as e:
                now[host] = {"name": name or before.get("name") or host, "state": "unavailable", "volume": None, "error": str(e)}
        changed = now != self.kodis
        self.kodis = now
        if changed:
            self.on_changed()

    # ---- one Kodi ----------------------------------------------------------------
    def ask(self, host: str, method: str, params: Optional[dict] = None) -> Any:
        user = str(self.config.get("user") or "")
        try:
            answer = requests.post(f"http://{host}/jsonrpc", timeout=TIMEOUT,
                                   json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                                   auth=(user, str(self.config.get("password") or "")) if user else None)
        except requests.RequestException as e:
            raise OutputError("unavailable", type(e).__name__) from e
        if answer.status_code == 401:
            raise OutputError("failed", "wrong user name or password")
        try:
            data = answer.json()
        except ValueError as e:
            raise OutputError("failed", "not Kodi") from e
        if "error" in data:
            raise OutputError("failed", str(data["error"].get("message") or data["error"]))
        return data.get("result")

    def _known(self, output_id: str) -> str:
        if output_id not in self.kodis:
            raise OutputError("not_found", output_id)
        return output_id

    def _doing(self, host: str) -> tuple[str, Optional[int]]:
        """(state, the player's number)"""
        players = self.ask(host, "Player.GetActivePlayers") or []
        # a picture before music, if there are both
        player = next((p for p in players if p.get("type") == "video"), players[0] if players else None)
        if player is None:
            return "idle", None
        speed = (self.ask(host, "Player.GetProperties", {"playerid": player["playerid"], "properties": ["speed"]}) or {}).get("speed")
        return "playing" if speed else "paused", player["playerid"]

    def outputs(self) -> list[dict[str, Any]]:
        return [{"id": host, "name": k["name"], "state": k["state"], "volume": k["volume"], "video": True}
                for host, k in self.kodis.items()]

    def play(self, output_id: str, uri: str, meta: dict[str, Any]) -> None:
        host = self._known(output_id)
        ask: dict[str, Any] = {"item": {"file": uri}}
        if meta.get("start"):
            ask["options"] = {"resume": clock(meta["start"])}
        self.ask(host, "Player.Open", ask)
        self.kodis[host]["state"] = "playing"
        if meta.get("title"):                     # Kodi would only show the address
            try:
                self.ask(host, "GUI.ShowNotification", {"title": str(meta["title"])[:100], "message": str(meta.get("artist") or " ")[:100]})
            except OutputError as e:
                LOG.debug(f"kodi: {e}")

    def control(self, output_id: str, action: str) -> None:
        host = self._known(output_id)
        _, player = self._doing(host)
        if player is None:
            if action == "stop":
                return
            raise OutputError("not_playing", output_id)
        if action == "stop":
            self.ask(host, "Player.Stop", {"playerid": player})
        elif action in ("pause", "resume"):
            self.ask(host, "Player.PlayPause", {"playerid": player, "play": action == "resume"})
        else:
            raise OutputError("invalid", action)
        self.kodis[host]["state"] = {"stop": "idle", "pause": "paused", "resume": "playing"}[action]

    def set_volume(self, output_id: str, volume: float) -> None:
        host = self._known(output_id)
        self.ask(host, "Application.SetVolume", {"volume": round(max(0.0, min(float(volume), 1.0)) * 100)})
        self.kodis[host]["volume"] = volume

    def state(self, output_id: str) -> dict[str, Any]:
        host = self._known(output_id)
        state, player = self._doing(host)
        out: dict[str, Any] = {"state": state, "volume": round((self.ask(
            host, "Application.GetProperties", {"properties": ["volume"]}).get("volume") or 0) / 100, 2)}
        if player is not None:
            item = (self.ask(host, "Player.GetItem", {"playerid": player, "properties": ["title", "artist", "album"]}) or {}).get("item") or {}
            out["title"] = item.get("title") or ""
            out["artist"] = ", ".join(item.get("artist") or [])
            out["album"] = item.get("album") or ""
        return out

    def status(self) -> dict[str, Any]:
        """Not ok: there are Kodis, and none answers."""
        errors = [k["error"] for k in self.kodis.values() if k.get("error")]
        return {"ok": not self.kodis or len(errors) < len(self.kodis), "error": errors[0] if errors else ""}

    def shutdown(self) -> None:
        self.stopping.set()
        if self.zconf is not None:
            self.zconf.close()
