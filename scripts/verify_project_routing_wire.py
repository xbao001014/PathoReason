"""Real isolated OpenCode, synthetic local upstreams, no paid inference or research."""
import argparse,asyncio,json,os,socket,subprocess,threading,time,sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pathoreason.provider_config import initialize,native_config,profile_key_env,PROVIDERS
from pathoreason.runtime import OpenCode

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--binary',required=True);args=parser.parse_args()
    root=args.output;root.mkdir(parents=True,exist_ok=False);calls=[];active=set();overlap=threading.Event();lock=threading.Lock()
    class Mock(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            pid=self.path.split('/')[1]
            assert self.headers.get('Authorization')=='Bearer synthetic-'+pid
            with lock:
                active.add(pid);calls.append({'provider':pid,'model':data.get('model'),'max_tokens':data.get('max_tokens'),'thinking':data.get('enable_thinking'),'effort':data.get('reasoning_effort')})
                if len(active)>=2:overlap.set()
            # The first two requests prove actual concurrent upstream connections.
            overlap.wait(15)
            self.send_response(200);self.send_header('Content-Type','text/event-stream');self.end_headers()
            chunks=[{'id':'fixture','object':'chat.completion.chunk','created':int(time.time()),'model':data['model'],'choices':[{'index':0,'delta':{'role':'assistant','content':'Synthetic routing verified.'},'finish_reason':None}]},{'id':'fixture','object':'chat.completion.chunk','created':int(time.time()),'model':data['model'],'choices':[{'index':0,'delta':{},'finish_reason':'stop'}],'usage':{'prompt_tokens':10,'completion_tokens':3,'total_tokens':13}}]
            for chunk in chunks:self.wfile.write(('data: '+json.dumps(chunk)+'\n\n').encode())
            self.wfile.write(b'data: [DONE]\n\n');self.wfile.flush()
            with lock:active.discard(pid)
    server=ThreadingHTTPServer(('127.0.0.1',0),Mock);threading.Thread(target=server.serve_forever,daemon=True).start()
    cfg={'data_root':str(root),'provider_profiles_enabled':True,'project_routing_enabled':True};initialize(cfg,'synthetic-key');native=native_config(cfg)
    for pid in PROVIDERS:native['provider'][pid]['options']['baseURL']=f'http://127.0.0.1:{server.server_port}/{pid}/v1'
    native.update(autoupdate=False,share='disabled',agent={'pathoreason-formal':{'mode':'primary','prompt':'Synthetic fixture. Reply briefly. No tools.','permission':{'*':'deny'}}})
    # This harness alone uses local HTTP endpoints. Public endpoint validation is unchanged.
    (root/'native.json').write_text(json.dumps(native));(root/'workspace').mkdir();(root/'runtime/control').mkdir(parents=True)
    (root/'runtime/control/opencode-password').write_text('synthetic-password');(root/'runtime/control/opencode.json').write_text(json.dumps({'output_token_max':65536,'project_routing_enabled':True}))
    env=dict(os.environ,OPENCODE_CONFIG=str(root/'native.json'),OPENCODE_SERVER_PASSWORD='synthetic-password',OPENCODE_DISABLE_PROJECT_CONFIG='true',OPENCODE_DISABLE_EXTERNAL_SKILLS='true',OPENCODE_DISABLE_AUTOUPDATE='true',OPENCODE_EXPERIMENTAL_OUTPUT_TOKEN_MAX='65536')
    for name in list(env):
        if name.endswith('API_KEY') or name.startswith('PATHOREASON_KEY_'):env.pop(name)
    for pid in PROVIDERS:env[profile_key_env(pid)]='synthetic-'+pid
    for category in ['config','data','cache','state']:
        path=root/category;path.mkdir();env['XDG_'+category.upper()+'_HOME']=str(path)
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    log=(root/'native.log').open('ab');proc=subprocess.Popen([args.binary,'serve','--pure','--hostname','127.0.0.1','--port',str(port)],cwd=root/'workspace',env=env,stdout=log,stderr=log)
    async def run():
        runtime=OpenCode(root,port,cfg);directory=str(root/'workspace')
        for _ in range(80):
            try:await runtime.health();break
            except Exception:await asyncio.sleep(.25)
        async def turn(pid,index):
            session=await runtime.call('POST','/session',directory,{'title':'Synthetic routing fixture','permission':[{'permission':'*','pattern':'*','action':'deny'}]})
            await runtime.prompt_formal(session['id'],directory,'msg_routingfixture'+str(index),'deepseek-v4-pro','Reply with the synthetic result.',reasoning_effort='none',output_limit_tokens=8192,provider_id=pid)
            for _ in range(160):
                messages=await runtime.messages(session['id'],directory)
                done=[m for m in messages if m['info'].get('role')=='assistant' and m['info'].get('time',{}).get('completed')]
                if done:
                    assert not any(m['info'].get('error') for m in done),done
                    return session['id']
                await asyncio.sleep(.25)
            raise AssertionError('Native completion missing')
        sessions=await asyncio.gather(turn('deepseek-direct',1),turn('dashscope-deepseek',2))
        assert overlap.is_set(),'Native upstream requests did not overlap'
        assert set(c['provider'] for c in calls)=={'deepseek-direct','dashscope-deepseek'}
        assert all(c['model']=='deepseek-v4-pro' and c['max_tokens']==8192 for c in calls)
        assert len(sessions)==2 and sessions[0]!=sessions[1]
        result={'same_raw_model':True,'explicit_provider':True,'separate_credentials':True,'native_upstream_overlap':True,'output_profile':8192,'native_sessions':len(sessions),'upstream_requests':len(calls),'paid_requests':0}
        (root/'result.json').write_text(json.dumps(result,indent=2));(root/'wire-metadata.json').write_text(json.dumps(calls,indent=2));print(json.dumps(result))
    try:asyncio.run(run())
    finally:
        proc.terminate()
        try:proc.wait(10)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()
        server.shutdown();log.close()
if __name__=='__main__':main()
