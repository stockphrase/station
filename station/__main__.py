"""Lets Station run with "python -m station", the same as the "station" command."""

import sys
from .cli import main

sys.exit(main())
