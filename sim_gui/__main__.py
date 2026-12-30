"""python -m sim_gui: the app of a copy that uv, pipx or pip has installed. A checkout and the builds have main.py for it."""
import sys

if __name__ == "__main__":
    try:
        from sim_gui.launch import main
        code = main()
    except SystemExit:
        raise
    except BaseException:
        import traceback
        words = "Workroom Agent could not start:\n\n" + traceback.format_exc()
        if sys.stderr is not None:
            print(words, file=sys.stderr)
        elif sys.platform == "win32":  # pythonw.exe: nobody would see why
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, words[-1500:], "Workroom Agent", 0x10)
        code = 1
    raise SystemExit(code)
