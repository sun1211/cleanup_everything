import sys

if sys.version_info < (3, 9):
    sys.stderr.write("clean_dump needs Python 3.11 or newer (3.9/3.10 work with the 'tomli' package).\n")
    sys.exit(2)

from .cli import main

sys.exit(main())
