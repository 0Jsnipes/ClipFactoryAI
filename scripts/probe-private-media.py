"""Inspect only HTTP statuses/error codes; never print signed URLs or credentials."""
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import automation
import httpx
from automation.storage import private_storage
from automation.store import Store

clip = Store().list('clips')[0]
storage = private_storage()
media = storage.sign('clips/' + clip['sha256'] + '.mp4')
parts = urlsplit(media['media_url'])
unsigned = urlunsplit((parts.scheme, parts.netloc, parts.path, '', ''))
with httpx.Client(timeout=30) as client:
    for label, url in [('signed', media['media_url']), ('unsigned', unsigned)]:
        with client.stream('GET', url, headers={'Range': 'bytes=0-1023'}) as response:
            code = None
            if response.is_error:
                data = response.read()[:16384]
                try:
                    parsed = ElementTree.fromstring(data)
                    code = parsed.findtext('Code')
                    if label == 'unsigned':
                        message = (parsed.findtext('Message') or '').lower()
                        print('unsigned error is missing authentication:', any(term in message for term in ['authorization', 'credential', 'signature']))
                except ElementTree.ParseError:
                    code = 'non_xml_error'
            print(label, response.status_code, code)
