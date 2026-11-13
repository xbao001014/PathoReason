"""Isolated real OpenCode + synthetic model. No research project or paid LLM calls.

The approved search uses a public software query; rejection and abort never search.
"""
import argparse,asyncio,json,os,socket,subprocess,sys,threading,time,shutil
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pathoreason.settings import ROOT,settings
from pathoreason.runtime import OpenCode


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    root=args.output.resolve();root.mkdir(parents=True,exist_ok=False)
    calls=[];results=[]
    class Model(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            seen=[m for m in body.get('messages',[]) if m.get('role')=='tool']
            calls.append({'tool_results':len(seen),'model':body['model']})
            delta={'role':'assistant','content':'Permission fixture finished.'} if seen else {
                'role':'assistant','tool_calls':[{'index':0,'id':'call_permission_fixture','type':'function',
                    'function':{'name':'websearch','arguments':json.dumps({'query':'OpenCode software documentation','numResults':2})}}]}
            self.send_response(200);self.send_header('Content-Type','text/event-stream');self.end_headers()
            for d,finish in [(delta,None),({},'stop' if seen else 'tool_calls')]:
                c={'id':'chatcmpl-fixture','object':'chat.completion.chunk','created':int(time.time()),'model':body['model'],
                    'choices':[{'index':0,'delta':d,'finish_reason':finish}]}
                self.wfile.write(('data: '+json.dumps(c)+'\n\n').encode())
            self.wfile.write(b'data: [DONE]\n\n');self.wfile.flush()
    server=ThreadingHTTPServer(('127.0.0.1',0),Model);threading.Thread(target=server.serve_forever,daemon=True).start()
    base={'provider':{'fixture':{'npm':'@ai-sdk/openai-compatible','name':'Fixture',
        'options':{'baseURL':f'http://127.0.0.1:{server.server_port}/v1','apiKey':'fixture-only'},
        'models':{'fixture':{'name':'fixture','tool_call':True,'limit':{'context':128000,'output':8192}}}}},
        'enabled_providers':['fixture'],'model':'fixture/fixture','small_model':'fixture/fixture','autoupdate':False,'share':'disabled',
        'agent':{'fixture':{'mode':'primary','prompt':'Synthetic permission fixture. Search once, then finish.',
            'permission':{'*':'deny','websearch':'ask'}}}}
    async def phase(patched):
        folder=root/('patched' if patched else 'baseline');folder.mkdir();workspace=folder/'workspace';workspace.mkdir()
        config={**base,**({'plugin':[(ROOT/'plugins/websearch-permission.mjs').as_uri()]} if patched else {})}
        (folder/'config.json').write_text(json.dumps(config))
        control=folder/'runtime/control';control.mkdir(parents=True);(control/'opencode-password').write_text('fixture-password')
        env=dict(os.environ,OPENCODE_CONFIG=str(folder/'config.json'),OPENCODE_SERVER_PASSWORD='fixture-password',
            OPENCODE_DISABLE_PROJECT_CONFIG='true',OPENCODE_DISABLE_EXTERNAL_SKILLS='true',OPENCODE_DISABLE_AUTOUPDATE='true',OPENCODE_ENABLE_EXA='1')
        for k in ['DEEPSEEK_API_KEY','DASHSCOPE_API_KEY','OPENAI_API_KEY','PATHOREASON_PROVIDER_API_KEY','EXA_API_KEY','PARALLEL_API_KEY']:
            env.pop(k,None)
        env.pop('OPENCODE_PURE',None);env['OPENCODE_DISABLE_DEFAULT_PLUGINS']='true'
        for category in ['config','data','cache','state']:
            path=folder/('xdg-'+category);path.mkdir();env['XDG_'+category.upper()+'_HOME']=str(path)
        # Use the installed, version-pinned SDK cache; no registry download is
        # necessary just to load our dependency-free local hook.
        installed=Path(settings()['data_root'])/'runtime/opencode/config/opencode'
        target=folder/'xdg-config/opencode';target.mkdir(exist_ok=True)
        for name in ['package.json','package-lock.json','bun.lock','bun.lockb','node_modules']:
            source=installed/name
            if source.is_dir():shutil.copytree(source,target/name)
            elif source.is_file():shutil.copy2(source,target/name)
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        with (folder/'native.log').open('ab') as log:
            proc=subprocess.Popen([settings()['opencode_binary'],'serve',*([] if patched else ['--pure']),'--hostname','127.0.0.1','--port',str(port)],cwd=workspace,env=env,stdout=log,stderr=log)
            r=OpenCode(folder,port)
            try:
                for _ in range(100):
                    try:await r.call('GET','/global/health');break
                    except Exception:await asyncio.sleep(.2)
                for choice in (['abort'] if not patched else ['reject','once']):
                    sid=(await r.call('POST','/session',str(workspace),{'title':'Permission fixture '+choice,
                        'permission':[{'permission':'*','pattern':'*','action':'deny'},{'permission':'websearch','pattern':'*','action':'ask'}]}))['id']
                    await r.call('POST',f'/session/{sid}/prompt_async',str(workspace),{'agent':'fixture',
                        'model':{'providerID':'fixture','modelID':'fixture'},'parts':[{'type':'text','text':'Search public OpenCode software documentation once and finish.'}]})
                    pending=None
                    for _ in range(160):
                        async with r.client() as client:
                            response=await client.get('/permission',params={'directory':str(workspace)})
                        if response.status_code==400 or response.status_code==200 and response.json():
                            pending=response;break
                        await asyncio.sleep(.25)
                    assert pending is not None,'native tool did not request permission'
                    result={'patched':patched,'choice':choice,'permission_http':pending.status_code,'session':sid}
                    if not patched:
                        assert pending.status_code==400 and 'livecrawl' in pending.text,pending.text
                        result['error']=pending.json();await r.abort(sid,str(workspace))
                    else:
                        assert pending.status_code==200,pending.text
                        permission=next(x for x in pending.json() if x['sessionID']==sid)
                        assert permission['metadata']['livecrawl']=='fallback'
                        result['permission']=permission
                        # It must still be busy until a real approval/rejection is sent.
                        assert (await r.status(str(workspace)))[sid]['type']=='busy'
                        await r.call('POST','/permission/'+permission['id']+'/reply',str(workspace),{'reply':choice})
                        for _ in range(180):
                            if not (await r.status(str(workspace))).get(sid):break
                            await asyncio.sleep(.3)
                        assert not (await r.status(str(workspace))).get(sid),'tool remained busy after decision'
                        messages=await r.messages(sid,str(workspace))
                        tools=[p for m in messages for p in m.get('parts',[]) if p.get('type')=='tool']
                        assert len(tools)==1,tools
                        state=tools[0]['state'];result['tool_status']=state['status']
                        result['tool_error']=state.get('error');result['output_chars']=len(state.get('output',''))
                        assert state['status']==('error' if choice=='reject' else 'completed'),state
                        # OpenCode ends a denied tool turn without a second model
                        # call; an approved search must reach the final answer.
                        if choice=='once':assert any(m['info'].get('finish')=='stop' for m in messages),'model did not finish'
                    results.append(result);(root/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
                    print(json.dumps(result,ensure_ascii=False),flush=True)
            finally:
                proc.terminate()
                try:proc.wait(timeout=10)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
    try:
        asyncio.run(phase(False));asyncio.run(phase(True))
        (root/'summary.json').write_text(json.dumps({'passed':True,'cases':len(results),'paid_llm_requests':0,'synthetic_model_requests':len(calls)}))
    finally:server.shutdown()


if __name__=='__main__':main()
