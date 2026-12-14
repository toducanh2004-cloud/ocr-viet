"""Entry point for the frozen (PyInstaller) engine executable."""
import multiprocessing

from ocrviet.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
