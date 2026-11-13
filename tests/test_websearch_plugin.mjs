import assert from 'node:assert/strict';
import test from 'node:test';
import plugin from '../plugins/websearch-permission.mjs';
const hook=(await plugin())['tool.execute.before'];
test('minimal native arguments become JSON-safe without changing permission policy',async()=>{
 const args={query:'synthetic query',numResults:10};
 await hook({tool:'websearch'},{args});
 assert.deepEqual(args,{query:'synthetic query',numResults:10,livecrawl:'fallback',type:'auto',contextMaxCharacters:10000});
});
test('explicit values and unrelated tools are preserved',async()=>{
 const args={query:'query',numResults:3,livecrawl:'preferred',type:'deep',contextMaxCharacters:500};
 await hook({tool:'websearch'},{args});
 assert.deepEqual(args,{query:'query',numResults:3,livecrawl:'preferred',type:'deep',contextMaxCharacters:500});
 const bash={command:'echo fixture'};
 await hook({tool:'bash'},{args:bash});
 assert.deepEqual(bash,{command:'echo fixture'});
});
