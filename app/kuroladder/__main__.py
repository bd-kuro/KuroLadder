import os
import sys
import traceback


def run():
    try:
        from .server import main
        sys.exit(main(open_window="--no-window" not in sys.argv))
    except SystemExit:
        raise
    except BaseException:
        # No console (pythonw): leave the reason where the player can find it.
        try:
            from .core import data_dir
            with open(os.path.join(data_dir(), "startup_error.txt"), "w", encoding="utf-8") as f:
                f.write(traceback.format_exc())
        except Exception:
            pass
        raise


if __name__ == "__main__":
    run()
