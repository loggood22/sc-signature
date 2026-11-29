# PyInstaller needs a top-level script; the package entry point uses a relative import.
import sys

from sc_signature.app import main

sys.exit(main())
