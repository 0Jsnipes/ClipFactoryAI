"""Check built client assets for configured server credentials without printing them."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import automation

names = ('GEMINI_API_KEY', 'GHL_ACCESS_TOKEN', 'AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'OPENAI_API_KEY')
secrets = [os.environ[name].encode() for name in names if len(os.getenv(name, '')) >= 8]
files = [p for p in Path('dashboard/dist').rglob('*') if p.is_file()]
leaks = sum(any(secret in path.read_bytes() for secret in secrets) for path in files)
print({'client_files_checked': len(files), 'credential_values_checked': len(secrets), 'files_with_exposed_credentials': leaks})
sys.exit(1 if leaks else 0)
