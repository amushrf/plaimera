"""Pinned real-model adapters. Token limits apply to the full serialized prompt."""
import hashlib
import json
import pathlib
import urllib.error
import urllib.request

from ...domain.models import Blocked, Patch, Task, require, sha256_file
from ...domain.patch_contract import PATCH_CONTRACT_VERSION, patch_schema, step_catalog

class FrozenModel:
 def __init__(self,config,seed=None):
  self.config_path=pathlib.Path(config).resolve();self.config=json.loads(self.config_path.read_text());c=self.config
  self.url=c['endpoint'].rstrip('/');self.timeout=int(c.get('timeout_s',1200));self.usage={};self.last_response={}
  self.info={**c,'kind':c['backend'],'seed':int(seed if seed is not None else c.get('seed',1)),'temperature':0,'patch_contract_version':PATCH_CONTRACT_VERSION}
  require(c['backend'] in ('llama_cpp','ollama'),'unsupported model backend')
  require(int(c['context_tokens'])>int(c['output_tokens'])>0,'context/output budgets are invalid')
  require(c.get('wrapper') in ('plain','chatml','chatml_nothink'),'model wrapper must be explicit')
  self.check_identity();self.frozen_identity=self.info['runtime_fingerprint']
 def request(self,path,body=None):
  req=urllib.request.Request(self.url+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json'})
  try:
   with urllib.request.urlopen(req,timeout=self.timeout) as r:return json.loads(r.read())
  except (OSError,TimeoutError,json.JSONDecodeError) as e:raise Blocked('model endpoint unavailable: '+str(e))
 def check_identity(self):
  c=self.config
  if c['backend']=='llama_cpp':
   path=pathlib.Path(c['weights_path']).expanduser().resolve()
   require(path.is_file() and sha256_file(path)==c['weights_sha256'],'model weights missing or digest changed')
   props=self.request('/props');loaded=props.get('model_path') or props.get('model')
   require(loaded is not None and pathlib.Path(loaded).resolve()==path,'server is running a different weight file')
   settings=props.get('default_generation_settings',{});runtime_context=settings.get('n_ctx') or props.get('n_ctx')
   require(runtime_context is not None and int(runtime_context)>=int(c['context_tokens']),'server context is smaller than the declared model context')
   identity={'weights_sha256':c['weights_sha256'],'props':props,'runtime_version':c['runtime_version']}
  else:
   tags=self.request('/api/tags');match=[m for m in tags.get('models',[]) if m.get('name')==c['model']]
   require(len(match)==1 and match[0].get('digest')==c['model_digest'],'Ollama model digest mismatch')
   path=pathlib.Path(c['tokenizer_path']).expanduser().resolve()
   require(path.is_file() and sha256_file(path)==c['tokenizer_sha256'],'pinned model tokenizer missing or changed')
   from tokenizers import Tokenizer
   self.tokenizer=Tokenizer.from_file(str(path));runtime=self.request('/api/version')
   require(not c.get('runtime_version') or runtime.get('version')==c['runtime_version'],'Ollama runtime version differs from pinned configuration')
   identity={'model_digest':c['model_digest'],'tokenizer_sha256':c['tokenizer_sha256'],'runtime':runtime}
  fingerprint=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
  require(not hasattr(self,'frozen_identity') or self.frozen_identity==fingerprint,'loaded runtime identity changed during the run')
  self.info['runtime_fingerprint']=fingerprint
 def wrap(self,prompt):
  if self.config['wrapper']=='plain':return prompt
  text='<|im_start|>system\nReturn only the requested JSON patch. Cite bare evidence IDs exactly.<|im_end|>\n<|im_start|>user\n'+prompt+'<|im_end|>\n<|im_start|>assistant\n'
  # Qwen3's own template for enable_thinking=False: an empty reasoning block, so the JSON grammar
  # constrains the answer and not the opening of a reasoning trace.
  return text+'<think>\n\n</think>\n\n' if self.config['wrapper']=='chatml_nothink' else text
 def tokenize(self,prompt):
  raw=self.wrap(prompt)
  if self.config['backend']=='llama_cpp':return self.request('/tokenize',{'content':raw,'add_special':True})['tokens']
  return self.tokenizer.encode(raw,add_special_tokens=True).ids
 def prompt_tokens(self,prompt):return len(self.tokenize(prompt))
 def fits(self,prompt):return self.prompt_tokens(prompt)+int(self.config['output_tokens'])<=int(self.config['context_tokens'])
 def generate_patch(self,prompt,task):
  self.last_response={};self.usage={}
  self.check_identity();tokens=self.tokenize(prompt);c=self.config;self.usage={'prompt_tokens':len(tokens),'output_tokens':0}
  require(len(tokens)+int(c['output_tokens'])<=int(c['context_tokens']),'full prompt plus reserved output exceeds model context')
  # IDs are explicit and bounded by the same evidence guard used after generation.
  ids=['task:contract']
  for line in prompt.splitlines():
   if line.startswith('[') and '] ' in line:ids.append(line[1:line.index('] ')])
  spec=getattr(getattr(task,'case',None),'spec',{})
  case=getattr(task,'case',None);catalog=case.get('integration_catalog',{}) if hasattr(case,'get') else {}
  schema=patch_schema(task.step.permitted_files,ids,spec.get('target',{}).get('integration_edits'),step_catalog(task.step,catalog))
  if c['backend']=='llama_cpp':
   reply=self.request('/completion',{'prompt':tokens,'n_predict':int(c['output_tokens']),'seed':self.info['seed'],'temperature':0,'cache_prompt':False,'json_schema':schema,'stop':['<|im_end|>']})
   self.last_response=reply
   self.usage={'prompt_tokens':int(reply.get('tokens_evaluated',len(tokens))),'output_tokens':int(reply.get('tokens_predicted',0))}
   t=reply.get('timings') or {}
   if t:self.usage['timing']={'prompt_ms':t.get('prompt_ms'),'generation_ms':t.get('predicted_ms'),'prompt_tokens_per_s':t.get('prompt_per_second'),'output_tokens_per_s':t.get('predicted_per_second')}
   require(not reply.get('truncated') and reply.get('stop_type') not in ('limit','truncated'),'model output truncated or token-limited')
   raw=reply.get('content','')
  else:
   reply=self.request('/api/generate',{'model':c['model'],'prompt':self.wrap(prompt),'raw':True,'format':schema,'stream':False,'options':{'temperature':0,'seed':self.info['seed'],'num_ctx':int(c['context_tokens']),'num_predict':int(c['output_tokens'])}})
   self.last_response=reply
   evaluated=reply.get('prompt_eval_count')
   self.usage={'prompt_tokens':len(tokens),'evaluated_prompt_tokens':evaluated,'output_tokens':reply.get('eval_count')}
   ns=lambda k:reply.get(k)/1e6 if reply.get(k) is not None else None
   self.usage['timing']={'prompt_ms':ns('prompt_eval_duration'),'generation_ms':ns('eval_duration'),'total_ms':ns('total_duration'),'load_ms':ns('load_duration')}
   require(type(evaluated) is int and evaluated>=0,'Ollama prompt_eval_count is missing or invalid')
   if c.get('allow_prompt_cache'):
    # A lower evaluated count is consistent with cache reuse, but does not prove
    # tokenizer agreement. Keep the full pinned count for context budgeting.
    require(evaluated<=len(tokens),'Ollama evaluated more prompt tokens than the pinned tokenizer counts')
    self.usage['cached_prompt_tokens']=len(tokens)-evaluated
    self.usage['prompt_accounting']='cache_inferred' if evaluated<len(tokens) else 'exact'
   else:require(evaluated==len(tokens),'Ollama tokenizer count differs from pinned tokenizer')
   require(reply.get('done_reason')!='length','model output token-limited');raw=reply.get('response','')
  try:data=json.loads(raw)
  except json.JSONDecodeError as e:raise Blocked('model returned invalid JSON: '+str(e))
  return Patch.from_dict(data,task.step.id,task.attempt,raw=raw)


class OllamaModel:
    def __init__(self, url: str, model: str, seed: int = 0, timeout: int = 600,
                 num_ctx: int = 16384):
        self.url = url.rstrip("/")
        self.info = {"kind": "ollama", "url": self.url, "model": model, "seed": seed,
                     "temperature": 0, "num_ctx": num_ctx}
        self.timeout = timeout

    def generate_patch(self, prompt: str, task: Task) -> Patch:
        body = json.dumps({"model": self.info["model"], "prompt": prompt, "format": "json",
                           "stream": False,
                           "options": {"temperature": 0, "seed": self.info["seed"],
                                       "num_ctx": self.info["num_ctx"]}}).encode()
        req = urllib.request.Request(self.url + "/api/generate", data=body,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                reply = json.loads(resp.read().decode())
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            raise Blocked(f"model endpoint {self.url} unavailable: {e}")
        text = reply.get("response", "")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise Blocked(f"model output is not JSON: {e}: {text[:200]!r}")
        return Patch.from_dict(data, task.step.id, task.attempt, raw=text)
