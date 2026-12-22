"""Pinned MiniLM neural embeddings; masked mean pooling and L2 normalization."""
import hashlib,json,pathlib
from ..domain.models import require,sha256_file
class SentenceEmbedder:
 def __init__(self,root):
  import numpy as np,onnxruntime as ort
  from tokenizers import Tokenizer
  self.np=np;self.root=pathlib.Path(root);self.cache={}
  expected={'model.onnx':'afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1','tokenizer.json':'da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0'}
  for name,sha in expected.items():require((self.root/name).is_file() and sha256_file(self.root/name)==sha,'embedding artifact missing or changed: '+name)
  self.info={'kind':'neural','model':'Xenova/all-MiniLM-L6-v2','revision':'751bff37182d3f1213fa05d7196b954e230abad9','files':expected,'dimensions':384}
  self.tokenizer=Tokenizer.from_file(str(self.root/'tokenizer.json'));self.tokenizer.enable_truncation(max_length=256);self.tokenizer.enable_padding(pad_id=0,pad_token='[PAD]')
  opts=ort.SessionOptions();opts.intra_op_num_threads=2
  self.session=ort.InferenceSession(str(self.root/'model.onnx'),sess_options=opts,providers=['CPUExecutionProvider'])
 def encode(self,texts):
  missing=list(dict.fromkeys(t for t in texts if t not in self.cache));np=self.np
  for offset in range(0,len(missing),24):
   batch=missing[offset:offset+24];enc=self.tokenizer.encode_batch(batch);ids=np.array([e.ids for e in enc],dtype=np.int64);mask=np.array([e.attention_mask for e in enc],dtype=np.int64);inputs={'input_ids':ids,'attention_mask':mask,'token_type_ids':np.zeros_like(ids)}
   hidden=self.session.run(None,{i.name:inputs[i.name] for i in self.session.get_inputs()})[0];v=(hidden*mask[:,:,None]).sum(axis=1)/np.maximum(mask.sum(axis=1)[:,None],1);v=v/np.maximum(np.linalg.norm(v,axis=1,keepdims=True),1e-12)
   for t,x in zip(batch,v):self.cache[t]=x
  return np.array([self.cache[t] for t in texts])
 def scores(self,query,docs):
  ids=list(docs);v=self.encode([query]+[docs[i] for i in ids]);return {i:float(v[n+1]@v[0]) for n,i in enumerate(ids)}
