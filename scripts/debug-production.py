"""Run a local pipeline command with environment credentials removed from output."""
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import automation

env = {**os.environ, 'GEMINI_MODEL': os.getenv('GEMINI_MODEL', 'gemini-3.5-flash-lite'),
       'OPENSHORTS_CLIP_WORKERS': '1', 'AUTOMATION_AI_MAX_USD': '0.5'}
secrets = [v for k, v in env.items() if any(word in k.upper() for word in ('KEY', 'TOKEN', 'SECRET', 'PASSWORD')) and len(v) > 5]
command = [sys.executable, '-u', 'main.py', *sys.argv[1:]]
process = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
for line in process.stdout:
    for secret in secrets:
        line = line.replace(secret, '[redacted]')
    print(line, end='', flush=True)
sys.exit(process.wait())
