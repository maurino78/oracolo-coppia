#!/usr/bin/env python3
"""Boxer Stock - valutazione lotti di ricambi BMW boxer 2V.

Uso:
    python boxer_stock.py                 analizza codici.csv
    python boxer_stock.py lotto_rossi.csv analizza un altro file
    python boxer_stock.py --demo          prova con dati finti, senza internet
    python boxer_stock.py --help          tutte le opzioni
"""
import sys

if sys.version_info < (3, 8):
    sys.exit("Serve Python 3.8 o più recente (hai {}.{}).".format(*sys.version_info[:2]))

from boxerstock.cli import main  # noqa: E402

if __name__ == "__main__":
    main()
