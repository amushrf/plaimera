#!/usr/bin/env python3
"""Independent Bleak central. Same adapter and procedure for source and target."""
import argparse,asyncio,json,pathlib,struct,time
SVC='12345678-1234-5678-1234-56789abcdef0';TEMP='12345678-1234-5678-1234-56789abcdef1'
FIXTURE=[bytes.fromhex(x) for x in ['c409','f3fd','350c']]
async def main(a):
 from bleak import BleakClient,BleakScanner
 out=pathlib.Path(a.out);out.parent.mkdir(parents=True,exist_ok=True);f=out.open('w');start=time.monotonic();failures=[];session=0;times=[];payloads=[];acquisition=False
 def emit(event,value='',**kw):f.write(json.dumps({'event':event,'session':session,'origin':'hil','scenario':a.scenario,'t':int((time.monotonic()-start)*1000),'char':'TEMP' if event in ['read','subscribe','unsubscribe','notify','write_denied'] else '','value':value,**kw})+'\n');f.flush()
 def assertion(ok,what):
  if not ok:failures.append(what);emit('assertion',what)
 def validate(data):
  b=bytes(data);assertion(len(b)==2,'TEMP length differs from two bytes')
  if len(b)==2:
   centi=struct.unpack('<h',b)[0];assertion(-4000<=centi<=12500,'TEMP out of driver range')
  if a.fixture:assertion(b in FIXTURE,'fixture payload changed or byte order wrong')
  return b
 def callback(_,data):
  b=validate(data);now=time.monotonic()
  if times:assertion(.7<=now-times[-1]<=1.5,'notification cadence outside declared 0.7..1.5 s')
  if a.fixture and payloads and b in FIXTURE and payloads[-1] in FIXTURE:assertion(FIXTURE[(FIXTURE.index(payloads[-1])+1)%3]==b,'fixture order wrong or duplicate notification')
  times.append(now);payloads.append(b);emit('notify',b.hex())
 try:
  for session in range(1,a.sessions+1):
   dev=await BleakScanner.find_device_by_address(a.address,timeout=15)
   if dev is None:raise RuntimeError('requested BLE device not found')
   emit('adv',dev.name or '')
   async with BleakClient(dev,timeout=20) as client:
    emit('connect');svc=client.services.get_service(SVC);assertion(svc is not None,'service UUID missing');char=client.services.get_characteristic(TEMP)
    if char is None:raise RuntimeError('TEMP characteristic missing')
    assertion('read' in char.properties and 'notify' in char.properties,'Read/Notify properties missing')
    assertion('write' not in char.properties and 'write-without-response' not in char.properties,'TEMP unexpectedly writable')
    emit('discovery','',service_uuid=SVC,characteristic_uuid=TEMP,properties=list(char.properties),descriptors=[d.uuid for d in char.descriptors])
    emit('read',validate(await client.read_gatt_char(char)).hex());await asyncio.sleep(1.2);emit('read',validate(await client.read_gatt_char(char)).hex())
    try:await client.write_gatt_char(char,b'\0\0',response=True);assertion(False,'write to read-only TEMP succeeded')
    except Exception:emit('write_denied')
    times.clear();payloads.clear();emit('subscribe','0100');await client.start_notify(char,callback)
    await asyncio.sleep(a.duration);assertion(len(payloads)>=max(2,int(a.duration*.65)),'insufficient continuous notifications')
    await client.stop_notify(char);emit('unsubscribe','0000');before=len(payloads);await asyncio.sleep(1.2);assertion(len(payloads)==before,'notification after unsubscribe');emit('read',validate(await client.read_gatt_char(char)).hex())
    times.clear();payloads.clear();emit('subscribe','0100');await client.start_notify(char,callback);await asyncio.sleep(3);assertion(len(payloads)>=2,'resubscription failed');await client.stop_notify(char)
   emit('disconnect')
   if a.scenario!='rapid':await asyncio.sleep(1.2)
 except Exception as e:acquisition=True;emit('acquisition_error',str(e))
 emit('result','',failures=len(failures),sessions=session,acquisition_error=acquisition);f.close();return 2 if acquisition else 1 if failures else 0
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--address',required=True);p.add_argument('--out',required=True);p.add_argument('--fixture',action='store_true');p.add_argument('--sessions',type=int,default=3);p.add_argument('--duration',type=float,default=12);p.add_argument('--scenario',choices=['stream','rapid','soak'],default='stream');a=p.parse_args()
 if not 1<=a.sessions<=32 or not 2<=a.duration<=3600:p.error('sessions must be 1..32 and duration 2..3600 seconds')
 raise SystemExit(asyncio.run(main(a)))
