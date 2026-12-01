import os
import sys

if __package__ in (None, ""):
    # spuštění přímo souboru (např. tlačítkem Run ve VS Code)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from zombie_survival.game import main
else:
    from .game import main

if __name__ == "__main__":
    main()
