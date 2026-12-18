# SPDX-License-Identifier: GPL-2.0-or-later
"""Allow ``python -m parcelvigor``, handy where console scripts are blocked."""

import sys

from parcelvigor.cli import main

sys.exit(main())
