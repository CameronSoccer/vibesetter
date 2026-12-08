# The visit log format (`vibesetter.visit/1`)

Vibesetter keeps a log of each visit home. It uses the log to show **What it learned** on the page. If you turn sharing on, it also writes the log to a file you can share: `~/.vibesetter/export/visits.jsonl`.

The file has one JSON object per line, one line per visit. It holds **only numbers and labels**.

## What's never in it

- No pictures, video, or sound.
- No faces, no voice, no words you said.
- No names, no Home Assistant people or device ids, no location.
- No free text. The plain-words summary ("Looks tired…"), the clues ("heavy eyes"), and the AI's explanation are left out.

## Example line

```json
{"corrected": true, "corrections": [{"after_seconds": 60, "field": "brightness", "from": 40, "to": 15}], "is_weekend": false, "minutes_away": 540, "part_of_day": "evening", "reading": {"confidence": 0.81, "energy": "low", "energy_score": 0.21, "mood": "calm", "signals": ["simulated", "context"]}, "schema": "vibesetter.visit/1", "time": "2026-12-07T19:00", "vibe": {"brightness": 40, "decided_by": "rules", "light_color": "#ffb46b", "music_style": "soft piano", "music_volume": 20, "temperature_c": 21.5, "used_past_changes": []}, "visit": 1, "weather": "rainy", "weekday": "Monday"}
```

## Fields

| Field | Type | Meaning |
|---|---|---|
| `schema` | text | Always `vibesetter.visit/1` for this version |
| `visit` | number | Visit counter in this home's log (1, 2, 3…). Not a person id |
| `time` | text | Local time of arrival, to the minute (`2026-12-07T19:00`) |
| `weekday` | text | `Monday` … `Sunday` |
| `is_weekend` | true/false | Saturday or Sunday |
| `part_of_day` | label | `morning`, `afternoon`, `evening`, `night` |
| `minutes_away` | number or null | How long the person was out, if known |
| `weather` | label or null | `sunny`, `cloudy`, `rainy`, `snowy`, … |
| `reading.energy` | label | `low`, `medium`, `high` |
| `reading.energy_score` | 0–1 | The number behind the energy label |
| `reading.mood` | label | `calm`, `happy`, `tense`, `sad` |
| `reading.confidence` | 0–1 | How sure the reading was |
| `reading.signals` | list of labels | Which senses were on: `camera`, `voice`, `simulated`, `context` |
| `vibe.light_color` | `#rrggbb` | Light color it chose |
| `vibe.brightness` | 0–100 | Light brightness |
| `vibe.music_style` | label | e.g. `soft piano`, `ambient`, `silence` |
| `vibe.music_volume` | 0–100 | Music volume |
| `vibe.temperature_c` | number | Temperature in °C |
| `vibe.decided_by` | label | `rules` or `ollama:<model>` |
| `vibe.used_past_changes` | list of labels | Settings taken from the person's earlier changes |
| `corrected` | true/false | Did the person change anything within the learning window |
| `corrections[]` | list | Each change: `field`, `from`, `to`, `after_seconds` (seconds after the vibe was set) |

## Turning it on and off

- Sharing is **off** by default. The demo page asks once, after your first visit home. You can also run `python -m vibesetter sharing on`, `off`, or `status`.
- While sharing is on, the file is rewritten after every visit and every change.
- Turning sharing off **deletes the file**. "Forget everything" empties it.
- Vibesetter never uploads the file. If you want to share it, you send it yourself.
