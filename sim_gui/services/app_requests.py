"""What the app asks of the network for itself (updates, price lists, lists of models), told to whoever
keeps a journal of it (sim_gui/lock_desk.py, a closed project's)."""

LISTENERS = []


def told(address, size=0):
    for listener in list(LISTENERS):
        try:
            listener(str(address), int(size))
        except Exception:
            pass  # a journal that fails stops no request of the app's
