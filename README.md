# <img src='https://raw.githubusercontent.com/emkay-voice/ovos-media-output-plugin-kodi/main/icon.png' card_color='#17B2E7' width='50' height='50' style='vertical-align:bottom'/> Kodi as a screen in the house

A Kodi in the living room – LibreELEC, OSMC or CoreELEC on a small box, or Kodi on a PC or an Android TV – as one of the
house's screens and speakers, for [ovos-PHAL-plugin-media-output](https://github.com/emkay-voice/ovos-PHAL-plugin-media-output):
"show the space channel in the living room" with [ovos-skill-tv](https://github.com/emkay-voice/ovos-skill-tv), or music in that room.
Made for [Emkay](https://emkay.ai) Home, works on any OpenVoiceOS with the speakers plugin.

```
pip install ovos-media-output-plugin-kodi
```

**Alpha.** Tried with Kodi 20 on Linux; tell us how it does with yours.

## Setting it up

1. In Kodi: *Settings → Services → Control → Allow remote control via HTTP*. With *Announce services to other systems* (under
   *General*) on, it is found by itself.
2. In the control panel (Speakers): give the Kodi its room. If it wasn't found, write its address, and its user name and password if
   it has them – the same for all your Kodis.

It plays the address it is given and fetches it itself, from the middle when asked to, and can be paused, stopped and turned up
and down. Home Assistant and its Kodi integration aren't needed.

**Its own channels.** If your Kodi has television – a tuner, Tvheadend, IPTV – [ovos-skill-tv](https://github.com/emkay-voice/ovos-skill-tv)
knows its channels: "show DR1 in the living room", "what is on DR1?". They can only be seen on that Kodi.

**Your films and series.** "Play Matador" starts the first episode you haven't seen, and a film goes on from where you left it. That, too,
is on the Kodi whose library it is in.

The password is kept on the device and goes to Kodi over plain http on your own network, which is what Kodi offers.

## Without the control panel

The settings are in `~/.config/mycroft/mycroft.conf`, under `PHAL` → `ovos-PHAL-plugin-media-output` → `plugins` → `kodi`:

| Setting | Default | What it does |
|---|---|---|
| `hosts` | `""` | Kodi's address; more with commas between. Most are found by themselves |
| `user` | `""` | If Kodi wants one |
| `password` | `""` | And its password |
| `enabled` | `true` | The plugin itself. `false` turns it off |

For example, a Kodi that isn't found by itself:

```json
{
  "PHAL": {
    "ovos-PHAL-plugin-media-output": {
      "plugins": {
        "kodi": {
          "hosts": "192.168.1.30:8080",
          "user": "kodi",
          "password": "YOUR-PASSWORD"
        }
      }
    }
  }
}
```

If `mycroft.conf` already has a `PHAL` part, put this inside it. Restart OpenVoiceOS afterwards.

What the control panel sets goes over what is in the file.

## Questions and ideas

Ask, share an idea or show what you made in [Smart home](https://github.com/orgs/emkay-voice/discussions/categories/smart-home) in Emkay's discussions – reading needs no account. Something that doesn't work goes in this repo's [issues](https://github.com/emkay-voice/ovos-media-output-plugin-kodi/issues).

## License

Apache-2.0. Made by [emkay-voice](https://github.com/emkay-voice), maintained by Andreas Lorensen.

Kodi and its logo are trademarks of the XBMC Foundation, shown only to say what the plugin works with. The plugin is not made by or
connected with them.
