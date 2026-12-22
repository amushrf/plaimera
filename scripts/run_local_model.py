#!/usr/bin/env python3
"""Own a pinned llama-server and a model trial in one process/network namespace."""
import argparse,hashlib,json,os,pathlib,subprocess,sys,time,urllib.request,uuid
ROOT=pathlib.Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser();p.add_argument('--server',required=True);p.add_argument('--runtime-revision',required=True);p.add_argument('--workdir',default='runs/real-model');p.add_argument('--output-tokens',type=int,default=1536);p.add_argument('--methods',default='graphrag_spl,graphrag,text_rag,llm_only');p.add_argument('--command',choices=['migrate','evaluate'],default='migrate');p.add_argument('--protocol',default='model_smoke');a=p.parse_args()
 work=(ROOT/a.workdir).resolve();work.mkdir(parents=True,exist_ok=True);server=pathlib.Path(a.server).resolve();port=18686;endpoint=f'http://127.0.0.1:{port}';weights=ROOT/'vendor/models/qwen/coder-1.5b-q4.gguf'
 config={'backend':'llama_cpp','endpoint':endpoint,'weights_path':str(weights),'weights_sha256':'cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046','context_tokens':16384,'output_tokens':a.output_tokens,'wrapper':'chatml','seed':1,'timeout_s':1200,'runtime_version':a.runtime_revision,'runtime_binary_sha256':hashlib.sha256(server.read_bytes()).hexdigest()}
 cfg=work/'model-config.json';cfg.write_text(json.dumps(config,indent=2)+'\n')
 with (work/'server.log').open('w') as log:
  process=subprocess.Popen([str(server),'-m',str(weights),'--host','127.0.0.1','--port',str(port),'-c','16384','-np','1','-t','4','--no-webui'],stdout=log,stderr=subprocess.STDOUT)
  try:
   start=time.monotonic()
   while True:
    if process.poll() is not None:raise RuntimeError('model runtime ended during startup')
    try:
     with urllib.request.urlopen(endpoint+'/health',timeout=2) as r:
      if r.status==200:break
    except OSError:pass
    if time.monotonic()-start>120:raise RuntimeError('model runtime readiness timeout')
    time.sleep(.2)
   cmd=[sys.executable,'-m','plaimera',a.command,'--workdir',str(work/'trial'),'--protocol',a.protocol,'--model-config',str(cfg)]
   if a.command=="evaluate":cmd += ["--methods",a.methods]
   return subprocess.run(cmd,cwd=ROOT).returncode
  finally:
   process.terminate()
   try:process.wait(timeout=10)
   except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
if __name__=='__main__':raise SystemExit(main())
