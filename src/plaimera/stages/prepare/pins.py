"""Check working bytes against committed Git objects, including sparse clones."""
import hashlib,os,pathlib,subprocess
def git(repo,*args):
 p=subprocess.run(['git','-C',str(repo),*args],capture_output=True,timeout=180)
 if p.returncode:raise RuntimeError(p.stderr.decode(errors='replace')[:200])
 return p.stdout
def verify_repo(repo,linked_repos):
 repo=pathlib.Path(repo);problems=[];tracked={};links={}
 try:
  for raw in git(repo,'ls-tree','-rz','HEAD').split(b'\0'):
   if not raw:continue
   meta,path=raw.split(b'\t',1);mode,kind,sha=meta.decode().split();rel=path.decode()
   if mode=='160000':links[rel]=sha
   else:tracked[rel]=(mode,sha)
  sparse={s[2:].decode() for s in git(repo,'ls-files','-v','-z').split(b'\0') if s.startswith(b'S ')}
  staged=git(repo,'diff','--cached','--name-only','HEAD').decode().splitlines()
  if staged:problems.append('staged changes: '+', '.join(staged[:3]))
  for rel,(mode,sha) in tracked.items():
   p=repo/rel
   if not p.exists():
    if rel not in sparse:problems.append('deleted '+rel)
    continue
   b=os.readlink(p).encode() if p.is_symlink() else p.read_bytes();actual=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
   if actual!=sha:problems.append('modified '+rel)
  for folder,dirs,files in os.walk(repo):
   dirs[:]=[x for x in dirs if x!='.git' and str((pathlib.Path(folder)/x).relative_to(repo)) not in links]
   for name in files:
    rel=str((pathlib.Path(folder)/name).relative_to(repo))
    if rel not in tracked and rel not in links and rel!='.git':problems.append('untracked '+rel)
  for rel,sha in links.items():
   p=repo/rel
   if p.is_symlink():
    target=p.resolve()
    if target not in linked_repos or linked_repos[target]!=sha:problems.append('unverified driver link '+rel)
 except (OSError,subprocess.SubprocessError,RuntimeError) as e:problems.append(str(e))
 return problems
