#!/usr/bin/env python3
import subprocess, sys
cmd = [sys.executable, "-m", "PyInstaller", "--onefile", "--windowed",
       "--name", "puppy-3d", "--collect-all", "threedcore", "puppy_3d.py"]
print("Running:", " ".join(cmd))
raise SystemExit(subprocess.call(cmd))
