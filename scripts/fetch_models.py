#!/usr/bin/env python3
"""Download only immutable model artifacts and verify complete SHA-256 digests."""
import argparse,hashlib,pathlib,urllib.request
ROOT=pathlib.Path(__file__).resolve().parents[1]
ASSETS=[
 ('minilm/model.onnx','https://huggingface.co/Xenova/all-MiniLM-L6-v2/resolve/751bff37182d3f1213fa05d7196b954e230abad9/onnx/model_quantized.onnx','afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1'),
 ('minilm/tokenizer.json','https://huggingface.co/Xenova/all-MiniLM-L6-v2/resolve/751bff37182d3f1213fa05d7196b954e230abad9/tokenizer.json','da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0'),
 ('qwen/coder-1.5b-q4.gguf','https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/resolve/f86cb2c1fa58255f8052cc32aeede1b7482d4361/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf','cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046')]
def digest(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  while b:=f.read(1024*1024):h.update(b)
 return h.hexdigest()
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--llm',action='store_true');opts=a.parse_args()
 for rel,url,sha in ASSETS[:3 if opts.llm else 2]:
  p=ROOT/'models'/rel;p.parent.mkdir(parents=True,exist_ok=True)
  if not p.exists() or digest(p)!=sha:
   tmp=p.with_suffix(p.suffix+'.partial')
   urllib.request.urlretrieve(url,tmp)
   if digest(tmp)!=sha:raise SystemExit('SHA-256 mismatch: '+rel)
   tmp.replace(p)
  print('verified',rel,sha,flush=True)
