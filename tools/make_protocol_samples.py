#!/usr/bin/env python3
"""Regenerate deterministic public protocol samples."""
import sys

from make_synthetic_fixtures import main


if __name__ == "__main__":
    main(check="--check" in sys.argv[1:])
