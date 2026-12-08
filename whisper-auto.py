#!/usr/bin/env python3
"""Select CUDA when available and retry failed GPU decoding on CPU."""
import sys
from compute import dispatch

if __name__ == "__main__":
    raise SystemExit(dispatch(sys.argv[1:]))
