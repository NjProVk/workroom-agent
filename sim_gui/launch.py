"""Where Workroom Agent starts: the window, or with --cli the engine's console without it.

    python main.py                  the window
    python main.py --cli            the engine's own console (agent_sim/main.py) in this terminal
    python main.py --cli --help     every other argument goes to the console: its modes, flags and commands

Qt is not loaded for --cli, so the console also runs where PySide6 is not installed. It works in
the folder it is started from (or the one /set-project chose last) and reads the engine's own
config.ini, as agent_sim/main.py always has.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def console(arguments: list[str]) -> int:
    engine = ROOT / "agent_sim" / "main.py"
    if not engine.is_file():
        print(f"Workroom Agent: no engine at {engine.parent}", file=sys.stderr)
        return 1
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    sys.argv = [str(engine), *arguments]
    from agent_sim.main import main as engine_main
    try:
        result = engine_main()
    except KeyboardInterrupt:  # Ctrl+C outside a turn ends the console without a traceback
        return 130
    return result if isinstance(result, int) else 0


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if "--cli" in arguments:
        arguments.remove("--cli")
        return console(arguments)
    from sim_gui.app import main as window
    return window()
