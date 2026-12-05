#!/usr/bin/env python3
"""Run available static/dependency scanners; reports missing tools rather than pretending a scan ran."""
import shutil, subprocess, sys
root=__import__('pathlib').Path(__file__).resolve().parents[1]
checks=[("bandit",["bandit","-r","backend/app","-ll"]),("pip-audit",["pip-audit","-r","backend/requirements.txt"])]
missing=[]; failed=[]
for name,cmd in checks:
    if not shutil.which(cmd[0]): missing.append(name); print(f"SKIP {name}: tool not installed"); continue
    print("RUN",name)
    result=subprocess.run(cmd,cwd=root)
    if result.returncode: failed.append(name)
if missing: print("Install optional audit tools: pip install bandit pip-audit")
if failed: raise SystemExit("Security scan findings or errors: "+", ".join(failed))
if missing: raise SystemExit("Security scan incomplete; install missing tools and rerun")
print("Static/dependency scans completed. This is not a penetration test.")
