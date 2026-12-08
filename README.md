# Vibesetter

**When you get home, it reads you and sets the vibe.**

You walk in tired after a long day. The lights go soft and warm, quiet piano starts, and the heat comes up a little.
You walk in buzzing. It's bright, upbeat, and a bit cooler.
If it gets it wrong and you change something, it remembers for next time.

Everything runs in your home. Nothing is recorded. Nothing is sent to the cloud.

MIT licensed. Open source. Works today with **no smart-home gear**, in demo mode.

![The demo room: it read "Full of energy and happy" and set bright light and feel-good pop](docs/demo.jpg)

---

## How it works

```
  1. Arrive        2. Read you             3. Decide              4. Set            5. Learn
  ─────────        ──────────              ─────────              ──────            ────────
  You get    ──▶   Camera (face, eyes) ─┐  Local AI (Ollama)  ──▶ Lights      ──▶  You change
  home             Mic (tone, not words)├▶ or simple rules        Music            something?
  (Home            Time, day, weather   │  + what you changed     Temperature      It remembers.
  Assistant        How long you were out┘    last time            (or the demo
  or demo button)                                                   room)
```

**A Reading** is Vibesetter's guess about you, in plain words:

> *"Looks tired but settled. Slow walk, heavy eyes, quiet voice. Long day out (9 hours)."*
> energy: **low** · mood: **calm** · how sure: **82%**

**A Vibe** is what the room should feel like: light color and brightness, music style and volume, temperature, plus one sentence on why.

Every sense is optional. Turn on any mix of camera, mic, and context. If one breaks or isn't installed, the rest keep working. With no senses at all it guesses from the time of day and says it isn't sure.

## Privacy, plainly

- **No video or audio is ever saved.** The camera looks for about 3 seconds when you arrive. The frames stay in memory, become a few numbers (smiling? eyes open? moving?), and are thrown away.
- **The mic hears how you sound, not what you say.** No speech-to-text. It keeps loudness and pitch, then throws the sound away.
- **Nothing leaves your home.** The AI model runs on your computer (Ollama). Vibesetter only talks to your own Home Assistant and your own Ollama. The web page only listens on `127.0.0.1`, so only this computer can open it.
- **What is kept:** one small file (`~/.vibesetter/memory.sqlite3`) with the words-and-numbers readings, the vibes it set, and the changes you made. "Forget everything" on the page deletes it, or delete the file.

### What it learns, and sharing it

- **It teaches you first.** Each visit home goes into a log of numbers and labels: how you seemed (energy, mood, how sure it was, which senses were on), the vibe it chose, and what you changed. The page turns that log into plain sentences under **What it learned**, like *"When you look tired on weekdays, you turn the lights down."* All of this happens on your computer.
- **Sharing is off unless you say yes.** After your first visit home, the page asks you once, in plain words. If you say no, it never asks again.
- **If you say yes,** Vibesetter keeps that log in a file on this computer: `~/.vibesetter/export/visits.jsonl`. **Nothing is uploaded.** Vibesetter has no server to send it to. If you want to share the file, you send it yourself.
- **What's in the file:** only numbers and labels. Never pictures, sound, faces, voices, names, or the words it wrote about you. The exact format is in [docs/data-format.md](docs/data-format.md).
- **Turn it off anytime** with the "Your data" switch on the page, or `python -m vibesetter sharing off`. Turning it off deletes the file.

![The one-time question about saving a shareable log](docs/ask-once.jpg)

## Try the demo (5 minutes, no smart home needed)

You need Python 3.11 or newer.

```bash
git clone <this repo> vibesetter
cd vibesetter
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
python -m vibesetter demo
```

Your browser opens a pretend room. Then:

1. Choose how you feel ("Tired after a long day"), the time, and how long you were out.
2. Press **🏠 I just got home**. Turn the sound on to hear the music. It's made up on the spot in your browser.
3. Read what it saw in **What I read**, and why it chose the vibe in **The vibe I set**.
4. Don't like it? Change the light, music, or temperature and press **Save my change**. You have 10 minutes.
5. Arrive again feeling the same way. It uses your change.

**Make it smarter (optional): use a local AI model.**
Install [Ollama](https://ollama.com), then run `ollama pull llama3.1:8b`. The demo uses it automatically. If Ollama isn't running, simple built-in rules decide instead. Add `--no-llm` to force the rules.

**Let it really read you (optional): webcam and mic.**

```bash
pip install -e '.[camera,voice]'
python -m vibesetter demo --camera --voice
```

Pick "Use my camera / mic only" in the first menu. Look at the camera and say something when you press the button. On a Mac, the first time, allow camera and mic access for your Terminal app.

For better face reading, run `pip install -e '.[deepface]'` and set `use_deepface = true`. It's a bigger download, and it still runs on your computer.

`python -m vibesetter check` shows what's installed and connected. `python -m vibesetter sharing status` shows whether sharing is on.

## Connect your real home (Home Assistant)

[Home Assistant](https://www.home-assistant.io) is free, open-source software that runs your smart home. Vibesetter uses it to:
know when you get home, change the lights and thermostat, and play music.

1. In Home Assistant, open your profile, then **Security**, then **Long-lived access tokens**, then **Create token**. Copy it.
2. Copy the settings file and fill in your devices:
   ```bash
   cp config.example.toml config.toml
   export HA_TOKEN="paste-your-token-here"
   ```
   In `config.toml`, set `url`, your `lights`, `climate`, `media_player`, and optionally `people` and `weather_entity`.
   Entity ids are in Home Assistant under **Settings**, then **Devices & services**, then **Entities**.
3. Run it:
   ```bash
   python -m vibesetter home
   ```
   When a `person.*` in Home Assistant changes to **home**, Vibesetter reads you, picks a vibe, and sets it.
   If you change the lights, temperature, or volume within 10 minutes, it saves that as a correction.
   Open http://127.0.0.1:8765 to see what it read and why.

**Music:** install [Music Assistant](https://music-assistant.io) in Home Assistant. Vibesetter asks it to play the style by name ("soft piano"). To point a style at your own playlist, use `[music.styles]` in `config.toml`. If you don't use Music Assistant, set `use_music_assistant = false`, and it will use the plain media player.

**Where's the camera?** For now, the camera and mic belong to the computer running Vibesetter. So put that computer (a mini PC, an old laptop, or a Raspberry Pi 5) near the front door, with a USB webcam.

## What hardware makes it real

| Part | What it does | Example |
|---|---|---|
| A small always-on computer | Runs Vibesetter, Home Assistant and Ollama | Mini PC with 16 GB RAM (for the AI model), or Home Assistant Green plus a separate box for Ollama |
| USB webcam near the entry | Reads your face and movement | Any 1080p USB webcam |
| USB mic (or the webcam's) | Reads your voice tone | Any USB mic |
| Color smart bulbs | Light color and brightness | Philips Hue, IKEA Dirigera, or any Zigbee bulb with a Zigbee USB stick |
| Smart thermostat | Temperature | Ecobee, Nest, or any Home Assistant climate device |
| Speaker | Music | Sonos, Chromecast, or AirPlay speakers through Music Assistant |
| Presence | Knows you got home | Home Assistant phone app (free), or a door sensor |

## The pieces (for developers)

```
vibesetter/
  arrive.py          1. Arrive: Home Assistant person.* watcher
  read/              2. Read you: one plugin per sense, plus combine()
    simulated.py        demo person
    camera.py           OpenCV face, smile, eyes, movement (+ optional DeepFace)
    voice.py            loudness and pitch, never words
    context.py          time, day, minutes away, weather
  decide.py          3. Decide: OllamaDecider, RulesDecider, apply_learning()
  rooms.py           4. Set: FakeRoom, HomeAssistantRoom, ChangeWatcher
  learn.py           5. Learn: Memory (SQLite) + the de-identified visit log
  insights.py        "What it learned" sentences from the visit log
  sharing.py         off-by-default JSONL export of the visit log
  pipeline.py        ties the five steps together
  server.py, web/    the local web page
```

**Add a sense:** write a class with `name` and `read(arrival) -> Signal | None`. A `Signal` holds energy (0 to 1), mood scores, confidence, and short notes. Then switch it on in `read/__init__.py:build_readers`. `combine()` trusts each sense by its confidence.

**How learning works:** each change is saved with its situation, for example `calm/low/evening`. Next time, for each setting, it uses your newest change from the same situation, or else the same mood and energy at any time of day. Your changes always beat the AI. The AI also sees them in its prompt.

The core uses only Python's standard library. Camera, voice, and DeepFace are optional add-ons.

**Tests:**

```bash
python -m unittest discover -s tests -t .
```

## Honest limits (v0.1)

- Reading people is hard. The camera reads smiles, open eyes, and movement. It doesn't really know your feelings. That's why it shows how sure it is, and why your corrections matter most.
- It reads whoever is in front of the camera. It can't yet tell people apart, or handle two people arriving together.
- The camera and mic must be plugged into the computer running Vibesetter.

## License

MIT. See [LICENSE](LICENSE).
