"""Verify local data or restore the exact Mars Express PDS products."""
from pathlib import Path
import hashlib
import requests

base='https://pds-geosciences.wustl.edu/mex/mex-m-hrsc-5-refdr-dtm-v1/mexhrs_2001/data/3253/'
out=Path('benchmarks/mars002')
out.mkdir(exist_ok=True)
start=(12500+5)*6344
end=(16000+5)*6344-1
for name,product,digest in [
    ('h3253_0000_da4.img','da4','1ff3bac8af184551238869ec0125916c7d7941cce9829925a1cfcc182006f0e1'),
    ('nd4.bin','nd4','a5cd6b42356a2053cffd7e1f361c8bf10d293b0d381f8ef11d5d90b4418120b0')]:
    dest=out/name
    if dest.exists():
        data=dest.read_bytes()
    else:
        headers={'Range':f'bytes={start}-{end}'} if product=='nd4' else {}
        with requests.get(base+'h3253_0000_'+product+'.img',headers=headers,timeout=120,stream=True) as response:
            response.raise_for_status()
            if headers and response.status_code!=206:
                raise ValueError('Range unsupported')
            data=response.content
    if hashlib.sha256(data).hexdigest()!=digest:
        raise ValueError(f'Unexpected SHA-256 for {name}')
    if not dest.exists():
        with dest.open('xb') as f:
            f.write(data)
    print(name,'OK')
