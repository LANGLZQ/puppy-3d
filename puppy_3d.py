#!/usr/bin/env python3
"""小狗三维入口：无参数开 GUI，带参数走 CLI。"""
import sys
from threedcore.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
