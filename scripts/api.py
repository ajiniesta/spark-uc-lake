"""Configuración y pruebas sobre port-forwards de vida limitada."""
import json
import re
import subprocess
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

KUBE = ['kubectl', '--context=microk8s', '-n', 'plataforma']
UC = '/api/2.1/unity-catalog'


@contextmanager
def forward(service, port):
    command = KUBE + ['port-forward', '--address=127.0.0.1', f'svc/{service}', f':{port}']
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as proc:
        try:
            line = proc.stdout.readline()
            match = re.search(r'Forwarding from 127\.0\.0\.1:(\d+) ->', line)
            if not match:
                raise RuntimeError(f'No se pudo abrir port-forward a {service}')
            yield 'http://127.0.0.1:' + match[1]
        finally:
            proc.terminate()


def api(url, data=None, method=None):
    payload = json.dumps(data).encode() if data is not None else None
    req = Request(url, payload, {'Content-Type': 'application/json'}, method=method)
    with urlopen(req, timeout=60) as response:
        return json.load(response)


def ensure_resource(base, collection, name, data):
    try:
        api(f'{base}/{collection}/{name}')
    except HTTPError as err:
        if err.code != 404:
            raise
        api(f'{base}/{collection}', data)


def path_credentials(uc, location, operation):
    result = api(uc + '/temporary-path-credentials', {'url': location, 'operation': operation})
    creds = result['aws_temp_credentials']
    if not creds.get('session_token'):
        raise RuntimeError('UC no emitió token de sesión')
    return creds


def configure(uc, notebook):
    ensure_resource(uc, 'catalogs', 'lake', {'name': 'lake'})
    ensure_resource(uc, 'schemas', 'lake.demo', {'name': 'demo', 'catalog_name': 'lake'})
    path_credentials(uc, 's3://lakehouse/demo/prueba', 'PATH_READ')
    url = notebook + '/api/interpreter/setting'
    setting, = [s for s in api(url)['body'] if s['name'] == 'spark']
    props = setting['properties']
    changed = False
    for name, value in json.loads(Path('config/interpreter.json').read_text()).items():
        prop = props.setdefault(name, {'name': name, 'type': 'string'})
        if prop.get('value') != value:
            prop['value'] = value
            changed = True
    if changed:
        api(url + '/' + setting['id'], {k: setting[k] for k in ('properties', 'option', 'dependencies')}, 'PUT')
    marker = subprocess.check_output(KUBE + ['get', 'cm', 'lakehouse-note', '--ignore-not-found', '-o', 'name'])
    if not marker:
        notes = api(notebook + '/api/notebook')['body']
        note = next((n for n in notes if n.get('path', n.get('name', '')).strip('/') == 'Lakehouse'), None)
        note_id = note['id'] if note else api(notebook + '/api/notebook/import?notePath=%2FLakehouse',
                                               json.loads(Path('notebooks/lakehouse.json').read_text()))['body']
        subprocess.run(KUBE + ['create', 'cm', 'lakehouse-note', '--from-literal=id=' + note_id], check=True)
    print('Catálogo, esquema, emisión STS, intérprete y nota preparados.')


def test_sts(uc, storage):
    import boto3
    from botocore.exceptions import ClientError

    def client(creds):
        return boto3.client('s3', endpoint_url=storage, region_name='us-east-1',
                            aws_access_key_id=creds['access_key_id'], aws_secret_access_key=creds['secret_access_key'],
                            aws_session_token=creds['session_token'])

    table = api(uc + '/tables/lake.demo.prueba')
    bucket = 'lakehouse'
    if table['storage_location'].rstrip('/') != 's3://lakehouse/demo/prueba':
        raise RuntimeError('La tabla de prueba apunta a una ubicación inesperada')
    result = api(uc + '/temporary-table-credentials', {'table_id': table['table_id'], 'operation': 'READ'})
    reader = client(result['aws_temp_credentials'])
    commit = 'demo/prueba/_delta_log/00000000000000000000.json'
    if not reader.get_object(Bucket=bucket, Key=commit)['Body'].read(1):
        raise RuntimeError('El commit Delta está vacío')
    print('READ: lectura del commit Delta permitida')
    # Un objeto ajeno real distingue AccessDenied de NoSuchKey.
    prefix = 'diagnostico/' + uuid.uuid4().hex
    writer = client(path_credentials(uc, 's3://' + bucket + '/' + prefix, 'PATH_READ_WRITE'))
    foreign = {'Bucket': bucket, 'Key': prefix + '/control'}
    writer.put_object(**foreign, Body=b'control')
    try:
        if writer.get_object(**foreign)['Body'].read() != b'control':
            raise RuntimeError('No se ha podido verificar el objeto de control')
        for label, action, args in [('escritura', reader.put_object, {'Bucket': bucket, 'Key': 'demo/prueba/_probe-' + uuid.uuid4().hex}),
                                    ('lectura ajena', reader.get_object, foreign)]:
            try:
                action(**args)
            except ClientError as err:
                if err.response['Error']['Code'] != 'AccessDenied' or err.response['ResponseMetadata']['HTTPStatusCode'] != 403:
                    raise
                print(f'READ: {label} rechazada (403 AccessDenied)')
            else:
                raise RuntimeError(f'Permiso excesivo: {label} aceptada')
    finally:
        writer.delete_object(**foreign)


if __name__ == '__main__':
    with forward('catalogo', 8080) as catalog:
        if sys.argv[1] == 'configure':
            with forward('notebook', 8080) as zeppelin:
                configure(catalog + UC, zeppelin)
        elif sys.argv[1] == 'test-sts':
            with forward('storage', 8333) as s3:
                test_sts(catalog + UC, s3)
        else:
            sys.exit('Uso: api.py configure|test-sts')
