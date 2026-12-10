import sys

if __package__ in (None, ""):          # started as a script (PyInstaller, or "python path/to/__main__.py")
    import os
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from acbridge.app import main
else:
    from .app import main

sys.exit(main())
