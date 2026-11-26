"""Emite un Secret por la tubería privada de deploy; no se escribe en disco."""
import base64
import json
import secrets
import sys
from pathlib import Path

if sys.stdout.isatty():
    sys.exit('Usa scripts/deploy para generar el Secret.')

access = secrets.token_hex(10).upper()
key = secrets.token_hex(24)
iam = json.loads(Path('config/iam.json').read_text())
iam['sts']['signingKey'] = base64.b64encode(secrets.token_bytes(48)).decode()
s3 = {'identities': [{'name': 'catalogo', 'credentials': [{'accessKey': access, 'secretKey': key}],
                      'actions': ['Admin']}]}
print(json.dumps({'apiVersion': 'v1', 'kind': 'Secret', 'metadata': {'name': 'lakehouse'},
                  'stringData': {'postgres': secrets.token_hex(32), 'aws-id': access, 'aws-key': key,
                                 's3.json': json.dumps(s3), 'iam.json': json.dumps(iam)}}))
