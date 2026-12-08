"""Command line: `python -m vibesetter demo | home | check`."""

from __future__ import annotations

import argparse
import logging
import sys

from .config import load_config


def main(argv=None):
    p = argparse.ArgumentParser(prog="vibesetter", description="An AI that reads you and sets the vibe at home.")
    p.add_argument("--config", help="path to config.toml (default: ./config.toml)")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo", help="try it with no smart-home gear: opens a pretend room in your browser")
    d.add_argument("--camera", action="store_true", help="also read you through your webcam")
    d.add_argument("--voice", action="store_true", help="also listen to your voice tone (not words)")
    d.add_argument("--no-llm", action="store_true", help="skip Ollama, use simple rules")
    d.add_argument("--no-browser", action="store_true", help="don't open a browser tab")
    sub.add_parser("home", help="run for real with Home Assistant")
    sub.add_parser("check", help="see what's installed and connected")
    sh = sub.add_parser("sharing", help="turn sharing of the de-identified visit log on or off (off by default)")
    sh.add_argument("choice", choices=["on", "off", "status"])
    args = p.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    cfg = load_config(args.config)

    if args.cmd == "demo":
        cfg["general"]["mode"] = "demo"
        if args.camera:
            cfg["signals"]["camera"] = True
        if args.voice:
            cfg["signals"]["voice"] = True
        if args.no_llm:
            cfg["decide"]["use_ollama"] = False
        from .server import serve
        from .pipeline import Vibesetter

        serve(Vibesetter(cfg), cfg, open_browser=not args.no_browser)
    elif args.cmd == "home":
        run_home(cfg)
    elif args.cmd == "sharing":
        sharing_cmd(cfg, args.choice)
    else:
        check(cfg)


def sharing_cmd(cfg, choice):
    from .config import data_dir
    from .learn import Memory
    from .sharing import Sharing

    sh = Sharing(Memory(data_dir(cfg) / "memory.sqlite3"), cfg["sharing"]["export_dir"])
    if choice == "on":
        sh.set_enabled(True)
        print(f"Sharing is on. The de-identified log is at {sh.path}.\n"
              "Vibesetter doesn't send it anywhere. You decide who gets it.")
    elif choice == "off":
        sh.set_enabled(False)
        print("Sharing is off. The export file was deleted.")
    else:
        print(f"Sharing is {'on' if sh.enabled else 'off'}. File: {sh.path} "
              f"({'exists' if sh.path.exists() else 'none'})")


def _ha(cfg):
    from .homeassistant import HomeAssistant

    h = cfg["home_assistant"]
    return HomeAssistant(h["url"], h["token"])


def run_home(cfg):
    import threading

    from .arrive import HomeAssistantArrivals
    from .pipeline import Vibesetter
    from .server import serve

    cfg["general"]["mode"] = "home"
    cfg["signals"]["simulated"] = False
    try:
        ha = _ha(cfg)
    except ValueError as e:
        sys.exit(str(e))
    if not ha.ping():
        sys.exit(f"Can't reach Home Assistant at {cfg['home_assistant']['url']}. Check the url and token.")
    vs = Vibesetter(cfg, ha=ha)
    arrivals = HomeAssistantArrivals(ha, cfg["home_assistant"]["people"], cfg["home_assistant"]["poll_seconds"])
    threading.Thread(target=arrivals.watch, args=(vs.arrive,), daemon=True).start()
    serve(vs, cfg, open_browser=False)


def check(cfg):
    def line(ok, what, hint=""):
        print(f"  {'✔' if ok else '✘'} {what}" + (f"  ({hint})" if hint and not ok else ""))

    print(f"Vibesetter check (config: {cfg.get('_path', 'defaults')})")
    for mod, what, extra in (("cv2", "Camera reading (OpenCV)", "camera"),
                             ("sounddevice", "Voice reading (sounddevice)", "voice")):
        try:
            __import__(mod)
            line(True, what)
        except ImportError:
            line(False, what, f"pip install '.[{extra}]'")
    from .decide import OllamaDecider

    dc = cfg["decide"]
    line(OllamaDecider(dc["ollama_url"], dc["model"]).available(), f"Ollama with model {dc['model']}",
         f"install Ollama, then: ollama pull {dc['model']}  (rules work without it)")
    try:
        ok = _ha(cfg).ping()
    except ValueError:
        ok = False
    line(ok, f"Home Assistant at {cfg['home_assistant']['url']}", "only needed for `home` mode")


if __name__ == "__main__":
    main()
