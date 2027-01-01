from pathlib import Path
import hashlib,subprocess,os,json,tempfile,sys
root=Path(__file__).parent.resolve()
def sha(b):return hashlib.sha256(b if isinstance(b,bytes) else b.encode()).hexdigest()
def js(o):return json.dumps(o,separators=(',',':'))
with tempfile.TemporaryDirectory(dir=root) as tmp:
 t=Path(tmp); d=t/'fixture'; d.mkdir()
 bb=t/'bb-double';bb.write_bytes((root/'bb-double').read_bytes());bb.chmod(0o700)
 env=dict(BB_CLI=str(bb),PATH='/usr/bin:/bin')
 def probe(action,rc):
  r=subprocess.run([root/'attempt',sha(bb.read_bytes()),d,bb,action],env=env,capture_output=True,timeout=30)
  assert r.returncode==rc,(action,r.returncode,rc,r.stderr[:400])
  return r.stdout
 def put(k,x): (d/k).write_text(x)
 for k,x in dict(repo='nova',task='test',base='1608624d08f099c10fa6703d981e73a976d9769a',tree='91b6d9ca911b3fd86b7ed3f8f145d947384a87a0',rights='example.nv',checks='PASS',snapshot='fixture',mode='accept').items():put(k,x)
 put('change.patch','synthetic')
 for role in ['author','reviewer']:
  p=d/(role+'.agent'); p.mkdir()
  text='author' if role=='author' else 'Read once: '+str(d/'challenge')
  (p/'prompt').write_text(text)
  argv=['thread','spawn','--prompt-file',str(p/'prompt'),'--json']
  manifest='\n'.join([js(v) for v in [str(bb),'thr_p',*argv]]+[sha(text)])
  request=js(dict(instruction='PilotSpawn',input=sha(manifest)))
  key=sha('pilot-'+sha(request)+':agent-1')
  for k,v in dict(manifest=manifest,issued=key,**{'agent.json':request}).items():(p/k).write_text(v)
  answer=json.loads(subprocess.check_output([bb,*argv],env=env))['id']
  receipt=js(dict(key=key,digest=sha(request),answer=answer))
  (p/'receipt').write_text(receipt)
  put(role+'.id',answer+'\n')
  (p/'completed').write_text(f'instance pilot-{sha(request)}\nfinished Done\n{answer}\n')
 # Self-consistent forgeries must be refused before anything is published.
 def refuse(changes):
  old=[(q,q.read_bytes()) for q,_ in changes]
  try:
   for q,v in changes: q.write_bytes(v)
   assert probe('challenge',3)==b'' and not (d/'challenge').exists()
  finally:
   for q,v in old: q.write_bytes(v)
 def receipt(role,**swap):
  o=json.loads((d/(role+'.agent/receipt')).read_text());o.update(swap)
  return js(o).encode()
 other=sha('unissued')
 for role in ['author','reviewer']:
  refuse([(d/(role+'.agent/issued'),other.encode()),(d/(role+'.agent/receipt'),receipt(role,key=other))])
 a=d/'author.agent/receipt';b=d/'reviewer.agent/receipt'
 refuse([(a,b.read_bytes()),(b,a.read_bytes())])
 same=(d/'author.id').read_bytes();request=(d/'reviewer.agent/agent.json').read_bytes()
 refuse([(d/'reviewer.id',same),(d/'reviewer.agent/completed',f'instance pilot-{sha(request)}\nfinished Done\n'.encode()+same),(d/'reviewer.agent/receipt',receipt('reviewer',answer=same.decode().strip()))])
 challenge=probe('challenge',0)
 subject=['alula-review-v2',sha('nova'),'demo','1',sha('test'),'2','3','4']
 for role in ['author','reviewer']:
  subject.extend([role,(d/(role+'.id')).read_text().strip(),sha((d/(role+'.agent/agent.json')).read_bytes())])
 subject.extend([sha(text),(d/'base').read_text(),(d/'tree').read_text(),sha('synthetic'),sha('example.nv'),sha('PASS'),sha('fixture')])
 assert challenge.decode()==' '.join([sha('synthetic'),sha('\n'.join(subject)),sha('fixture')])
 probe('check',3)
 stage=d/'part';stage.write_bytes(challenge);stage.chmod(0o400)
 with stage.open('rb') as f:os.fsync(f.fileno())
 os.link(stage,d/'challenge');stage.unlink()
 fd=os.open(d,os.O_DIRECTORY);os.fsync(fd);os.close(fd)
 try:os.link(d/'task',d/'challenge');raise AssertionError
 except FileExistsError:pass
 if len(sys.argv)>1:
  subprocess.run([sys.executable,'-IB',root/'compare_turn.py',sys.argv[1],d,bb],check=True)
 for mode in 'accept reject parent busy tell prompt answer reuse partial huge legacy missing foreign duplicate turn empty late extra lost change'.split():
  put('mode',mode)
  probe('check',dict(accept=0,reject=2).get(mode,3))
  print(mode,'PASS')
 put('rights','example.nv');put('mode','accept')
 for role in ['author','reviewer']:
  for kind in ['key','bytes']:
   files=[d/(role+'.agent')/item for item in ['issued','receipt']]
   saved=[p.read_bytes() for p in files]
   put('mode',role+'-'+kind)
   probe('check',3)
   assert files[1].read_bytes()!=saved[1]
   for p,data in zip(files,saved):p.write_bytes(data)
   put('mode','accept')
   probe('check',0)
 print('PASS 4 pre-publication conflicts and 4 changes during log read')
 for name in ['change.patch','reviewer.agent/receipt','reviewer.agent/completed','author.agent/issued','reviewer.agent/prompt','reviewer.id','checks','snapshot']:
  p=d/name;old=p.read_bytes();p.unlink();probe('check',3);p.write_bytes(b'X'+old[1:]);probe('check',3);p.write_bytes(old)
 probe('check',0);probe('check',0)
 assert len(list(d.glob('*.spawn')))==2
 print('PASS 8 missing and 8 altered inputs, immutable publication, replay without reissue')
