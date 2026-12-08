#!/usr/bin/env python3
"""Build/test/export a shareable Docker image, or package reviewed source.

Uses only Python's standard library and the Docker CLI. Never exports volumes,
credentials, media or a running container. Run --help for examples.
"""
import argparse
from datetime import datetime,timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

try:
    from .privacy_check import ROOT, files, audit
except ImportError:
    from privacy_check import ROOT, files, audit


def run(args, **kwargs):
    # A list of arguments avoids shell expansion of image names and paths.
    return subprocess.run(args,check=True,**kwargs)


def checksum(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    sidecar=path.with_name(path.name+'.sha256')
    sidecar.write_text(h.hexdigest()+'  '+path.name+'\n',encoding='utf-8')
    return h.hexdigest()


def revision(root):
    try:return subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],stderr=subprocess.DEVNULL,text=True).strip()
    except (OSError,subprocess.CalledProcessError):return 'source-archive'


def prepare_context(root,dest):
    result=audit(root)
    if result['findings']:
        raise ValueError('Privacy check failed. Run tools/privacy_check.py for filenames/line numbers.')
    for src in files(root):
        target=dest/src.relative_to(root);target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,target)
    return result


def split_archive(archive,part_mib=1800):
    if not archive.name.endswith('.tar.gz') or not 1 <= part_mib <= 1900:
        raise ValueError('Use a .tar.gz archive and a part size of 1–1900 MiB')
    parts=[];whole=hashlib.sha256();limit=part_mib*1024*1024
    with archive.open('rb') as source:
        while first:=source.read(min(limit,1024*1024)):
            path=archive.with_name(archive.name+f'.part-{len(parts)+1:02d}')
            h=hashlib.sha256();size=0
            with path.open('xb') as out:
                block=first
                while block:
                    out.write(block);h.update(block);whole.update(block);size+=len(block)
                    if size==limit:break
                    block=source.read(min(limit-size,1024*1024))
            parts.append(dict(file=path.name,bytes=size,sha256=h.hexdigest()))
    manifest=archive.with_name(archive.name+'.parts.json')
    manifest.write_text(json.dumps(dict(archive=archive.name,sha256=whole.hexdigest(),parts=parts),indent=2)+'\n',encoding='utf-8')
    return manifest


def join_archive(manifest,output=None):
    data=json.loads(manifest.read_text(encoding='utf-8'));name=data['archive']
    if Path(name).name!=name or not name.endswith('.tar.gz') or not data['parts']:
        raise ValueError('Invalid archive manifest')
    for part in data['parts']:
        if Path(part['file']).name!=part['file'] or not part['file'].startswith(name+'.part-'):
            raise ValueError('Invalid part filename')
    output=output or manifest.parent/name
    if output.exists():raise ValueError('Destination already exists')
    fd,name=tempfile.mkstemp(prefix='.'+output.name, suffix='.partial',dir=output.parent)
    temp=Path(name);whole=hashlib.sha256()
    try:
        with os.fdopen(fd,'wb') as out:
            for part in data['parts']:
                path=manifest.parent/part['file']
                if path.is_symlink():raise ValueError('Symlink part refused')
                h=hashlib.sha256();size=0
                with path.open('rb') as src:
                    for block in iter(lambda:src.read(1024*1024),b''):
                        out.write(block);h.update(block);whole.update(block);size+=len(block)
                if h.hexdigest()!=part['sha256'] or size!=part['bytes']:
                    raise ValueError('Part checksum/size mismatch')
        if whole.hexdigest()!=data['sha256']:raise ValueError('Archive checksum mismatch')
        temp.replace(output)
    finally:temp.unlink(missing_ok=True)
    return output


def main():
    p=argparse.ArgumentParser(description=__doc__,epilog='Example: python tools/docker_release.py build --target cpu --archive dist/anime-study-cpu.tar.gz')
    sub=p.add_subparsers(dest='command',required=True)
    b=sub.add_parser('build',help='Build, test, and optionally save an image archive')
    b.add_argument('--target',choices=['cpu','gpu'],default='cpu')
    b.add_argument('--tag',help='Default: anime-study:<VERSION>-<target>')
    b.add_argument('--archive',type=Path,help='Write a .tar.gz for docker load')
    b.add_argument('--cuda-architectures',default=os.environ.get('CUDA_ARCHITECTURES','75'))
    b.add_argument('--skip-tests',action='store_true',help='Skip container unit tests (not recommended for releases)')
    b.add_argument('--test-gpu',action='store_true',help='Grant --gpus all to the test container')
    s=sub.add_parser('source',help='Package allowlisted source, never local runtime files/history')
    s.add_argument('--output',type=Path,required=True)
    split=sub.add_parser('split',help='Split a large image archive into checksummed GitHub-sized parts')
    split.add_argument('archive',type=Path)
    split.add_argument('--part-mib',type=int,default=1800)
    join=sub.add_parser('join',help='Verify and reassemble downloaded image parts')
    join.add_argument('manifest',type=Path)
    join.add_argument('--output',type=Path)
    args=p.parse_args()
    if args.command=='split':print(split_archive(args.archive,args.part_mib));return 0
    if args.command=='join':print('Verified image archive:',join_archive(args.manifest,args.output));return 0
    version=(ROOT/'VERSION').read_text().strip();ref=revision(ROOT)
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:[-.][a-zA-Z0-9.-]+)?',version):raise ValueError('Invalid VERSION')
    with tempfile.TemporaryDirectory(prefix='anime-study-release-') as directory:
        context=Path(directory);result=prepare_context(ROOT,context)
        if args.command=='source':
            args.output.parent.mkdir(parents=True,exist_ok=True)
            with zipfile.ZipFile(args.output,'w',zipfile.ZIP_DEFLATED) as z:
                for src in files(context):z.write(src,src.relative_to(context).as_posix())
            print('Source archive:',args.output);print('SHA-256:',checksum(args.output));return 0
        tag=args.tag or f'anime-study:{version}-{args.target}'
        if tag.startswith('-') or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._/:@-]*',tag):raise ValueError('Invalid image tag')
        run(['docker','build','--target',args.target,'--build-arg',f'APP_VERSION={version}',
             '--build-arg',f'VCS_REF={ref}','--build-arg',f'CUDA_ARCHITECTURES={args.cuda_architectures}',
             '--tag',tag,str(context)])
        if not args.skip_tests:
            run(['docker','run','--rm',*(['--gpus','all'] if args.test_gpu else []),
                 '--entrypoint','python',tag,'-m','unittest','-v'])
        info=json.loads(subprocess.check_output(['docker','image','inspect',tag]))[0]
        manifest=dict(version=version,revision=ref,target=args.target,image=tag,image_id=info['Id'],
                      platform=info['Os']+'/'+info['Architecture'],created_at=datetime.now(timezone.utc).isoformat(),
                      container_tests='skipped' if args.skip_tests else 'passed',
                      privacy_check=result,includes_user_data=False)
        if args.archive:
            if not args.archive.name.endswith('.tar.gz'):raise ValueError('--archive must end with .tar.gz')
            args.archive.parent.mkdir(parents=True,exist_ok=True)
            temp=args.archive.with_name(args.archive.name+'.partial')
            try:
                # Docker streams only image layers/config, never mounted volumes.
                with temp.open('wb') as raw,gzip.GzipFile(filename='',mode='wb',fileobj=raw,compresslevel=1,mtime=0) as compressed:
                    child=subprocess.Popen(['docker','image','save',tag],stdout=subprocess.PIPE)
                    try:
                        shutil.copyfileobj(child.stdout,compressed,length=1024*1024)
                    finally:
                        child.stdout.close()
                    if child.wait():raise RuntimeError('docker image save failed')
                temp.replace(args.archive)
            finally:temp.unlink(missing_ok=True)
            manifest['archive_sha256']=checksum(args.archive)
            args.archive.with_name(args.archive.name+'.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
            print('Image archive:',args.archive)
            print('Load: docker load --input',args.archive)
        print(json.dumps(manifest,indent=2));return 0


if __name__=='__main__':
    try:raise SystemExit(main())
    except (ValueError,OSError,RuntimeError,subprocess.CalledProcessError) as exc:
        raise SystemExit(str(exc))
