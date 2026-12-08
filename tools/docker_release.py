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
    args=p.parse_args();version=(ROOT/'VERSION').read_text().strip();ref=revision(ROOT)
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
