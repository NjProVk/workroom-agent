"""Run from any directory: python /path/to/main.py (pythonw.exe: without a console).

python main.py --cli starts the engine's console instead of the window (sim_gui/launch.py)."""
import sys


def report(text):
    """Without a console (pythonw.exe) nobody would see why the app did not open."""
    if sys.stderr is not None:
        print(text, file=sys.stderr)
        return
    from pathlib import Path
    log = Path(__file__).resolve().parent / "agent-sim-start-error.log"
    try:
        log.write_text(text, encoding="utf-8")
    except OSError:
        pass
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text[-1500:] + f"\n\n{log}", "Workroom Agent", 0x10)


if __name__ == "__main__":
    try:
        from sim_gui.own_packages import alone
        alone()
        from sim_gui.launch import main
        code = main()
    except SystemExit:
        raise
    except BaseException:
        import traceback
        report("Workroom Agent could not start:\n\n" + traceback.format_exc())
        code = 1
    raise SystemExit(code)
