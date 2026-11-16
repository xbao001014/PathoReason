"""Verified final-answer presentation for terminal history; original records stay intact."""
import hashlib,json,re
from .persistence import ACTIVE,Conflict,encoded
from .runtime import visible_response


def source_digest(row):
    return hashlib.sha256(encoded({k:row[k] for k in ('id','status','native_message_id','text')}).encode()).hexdigest()


async def refresh_answer(store,runtime,tid):
    row=store.turn(tid)
    if row['status'] in ACTIVE:raise Conflict('answer_turn_active')
    if json.loads(row['document'])['model']['runtime']!='opencode':raise Conflict('answer_runtime_unsupported')
    conv=store.conversation(row['conversation_id'])
    if not conv['native_session']:raise Conflict('answer_native_session_missing')
    native=await runtime.messages(conv['native_session'],conv['directory'])
    visible=visible_response(native,row['native_message_id'])
    if not visible['user_seen'] or not visible['complete']:raise Conflict('answer_source_incomplete')
    text=visible['text'].strip()
    # Only remove the known standalone title envelope; never rewrite or summarize the answer.
    text=re.sub(r'(?m)^\s*<pathoreason_title>[^<>\n]*</pathoreason_title>\s*','',text).strip()
    # History may have redacted credentials. Never reintroduce bytes absent from the stored public reply.
    if text and text not in row['text']:raise Conflict('answer_source_mismatch')
    selected=[m['info']['id'] for m in native if m.get('info',{}).get('role')=='assistant' and m['info'].get('parentID')==row['native_message_id']]
    document={'text':text,'native_message_id':selected[-1],'projection_version':1}
    digest=source_digest(row)
    with store.connect(True) as db:
        store.check_conversation(db,row['conversation_id'])
        latest=db.execute('SELECT * FROM turns WHERE id=?',(tid,)).fetchone()
        if latest['status'] in ACTIVE or source_digest(latest)!=digest:raise Conflict('answer_source_changed')
        db.execute('INSERT INTO turn_answer_projection VALUES(?,?,?) ON CONFLICT(turn_id) DO UPDATE SET source_sha256=excluded.source_sha256,document=excluded.document',(tid,digest,encoded(document)))
    return {'turn_id':tid,'original_chars':len(row['text']),'display_chars':len(text),'original_records_unchanged':True,'source_sha256':digest}
