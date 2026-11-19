import asyncio
import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from test_p1_service import fixture, settled
from test_manuscript_review import setup, request_review, finish, decision, accepted
from pathoreason.guidance import Offer, OfferInput
from pathoreason.persistence import Conflict
from pathoreason.study_io import publish_artifact


async def draft_turn(fixture):
    s, r, v, cid, tid, body = await setup(fixture)
    request_review(s, v, cid, tid)
    await finish(s, r, tid)
    await s.manuscripts.decide(cid, decision(s, cid))
    r.hold = True
    await s.goals.tick()
    draft = s.store.turns(cid)[-1]['id']
    await accepted(s, draft)
    return s, r, v, cid, draft, body


def design_artifact(s, v, name='manuscript/figure-design-v1.md'):
    path = Path(v.workspace) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('# Figure design\n\nMain: method and primary endpoint. Supplementary: sensitivity.\n')
    return publish_artifact(s, v.project_id, name, 'Figure design').id


def design_offer(s, tid, artifact_id, scope='continue'):
    return OfferInput(turn_id=tid, grant=s.guidance.grant(tid), kind='figure_design',
        question='按这版主图/补图设计继续，还是补充或调整？', artifact_ids=[artifact_id],
        options=[{'id': 'design_continue', 'label': '按当前设计继续',
                  'description': '沿用当前主图与补图设计', 'scope': scope}])


def test_figure_design_requires_owner_draft_and_exact_artifact(fixture):
    async def case():
        s, r, v, cid, tid, body = await draft_turn(fixture)
        art = design_artifact(s, v)
        # A registered plan from the approved blueprint is valid for the same design.
        blueprint = s.manuscripts.view(cid)['approved'][0]
        plan = next(m['artifact_id'] for m in blueprint['materials'] if m['role'] == 'figure_plan')
        s.guidance.publish(design_offer(s, tid, plan))
        # The same draft offer cannot be filed twice for one source turn.
        with pytest.raises(Conflict, match='guidance_already_offered'):
            s.guidance.publish(design_offer(s, tid, art))
        r.hold = False
        await settled(s, tid)
        # A foreign conversation is not the manuscript owner.
        other = s.new_conversation(v.project_id, 'Side')
        r.hold = True
        side = await s.submit(other['id'], {**body, 'request_key': 'side_turn',
            'text': 'Side status question', 'goal_mode': 'single'})
        await accepted(s, side['turn']['id'])
        with pytest.raises(Conflict, match='manuscript_stage_required'):
            s.guidance.publish(design_offer(s, side['turn']['id'], art))
        await s.interrupt(side['turn']['id']); await settled(s, side['turn']['id'])
        await s.close()
    asyncio.run(case())


def test_figure_design_rejected_outside_draft_preparing(fixture):
    async def case():
        s, r, v, cid, tid, body = await setup(fixture)
        art = design_artifact(s, v)
        offer = design_offer(s, tid, art)
        with pytest.raises(Conflict, match='figure_design_draft_required'):
            s.guidance.publish(offer)
        assert s.guidance.view(tid) is None
        await s.interrupt(tid); await settled(s, tid)
        await s.close()
    asyncio.run(case())


def test_figure_design_click_one_shot_and_author_state_preserved(fixture):
    async def case():
        s, r, v, cid, tid, body = await draft_turn(fixture)
        art = design_artifact(s, v)
        before = s.manuscripts.view(cid)
        receipt = s.guidance.publish(design_offer(s, tid, art))
        view = s.guidance.view(tid)
        assert view.status == 'pending' and view.kind == 'figure_design'
        assert json.loads(s.guidance.prompt(tid).split('Current dialogue capability (never print its grant): ')[1].split('\n')[0])['grant'] == s.guidance.grant(tid)
        r.hold = False
        await settled(s, tid)
        view = s.guidance.view(tid)
        assert view.status == 'available' and len(view.options) == 1
        text = view.options[0].text()
        click = await s.submit(cid, {**body, 'request_key': 'design_click', 'text': text,
            'guidance_selection': {'guidance_id': receipt['guidance_id'], 'option_id': 'design_continue'}})
        await settled(s, click['turn']['id'])
        assert s.guidance.view(tid).status == 'selected'
        assert s.guidance.view(tid).selected_option_id == 'design_continue'
        prompt = r.calls[-1][3]
        assert art in prompt
        assert 'design feedback' in prompt and 'not author content approval' in prompt
        assert s.guidance.grant(click['turn']['id']) in prompt
        after = s.manuscripts.view(cid)
        assert (after['revision'], after['index'], after['status']) == (before['revision'], before['index'], before['status'])
        assert not after['author_content_approved']
        # Only an explicit confirmation suppresses the same design; this is one-shot.
        r.hold = True
        next_turn = await s.submit(cid, {**body, 'request_key': 'after_design', 'text': '继续核对当前状态'})
        await accepted(s, next_turn['turn']['id'])
        with pytest.raises(Conflict, match='figure_design_already_confirmed'):
            s.guidance.publish(design_offer(s, next_turn['turn']['id'], art))
        await s.interrupt(next_turn['turn']['id']); await settled(s, next_turn['turn']['id'])
        await s.close()
    asyncio.run(case())


def test_figure_design_freeform_in_continuous_goal_inherits_scope(fixture):
    async def case():
        s, r, v, cid, tid, body = await draft_turn(fixture)
        art = design_artifact(s, v)
        before = s.manuscripts.view(cid)
        receipt = s.guidance.publish(design_offer(s, tid, art))
        r.hold = False
        await settled(s, tid)
        feedback = '补充或调整图件：补充图 2 先补校准曲线；另外请说明当前审核状态。'
        result = await s.submit(cid, {**body, 'request_key': 'design_freeform', 'text': feedback})
        await settled(s, result['turn']['id'])
        with s.store.connect() as db:
            context = json.loads(db.execute('SELECT document FROM turn_guidance_context WHERE turn_id=?',
                (result['turn']['id'],)).fetchone()[0])
            config = json.loads(db.execute('SELECT document FROM runtime_configs WHERE digest=?',
                (json.loads(s.store.turn(result['turn']['id'])['document'])['config_digest'],)).fetchone()[0])
        assert context['selected_option_id'] is None
        assert context['continuation_scope'] == 'standard'
        assert config['execution_scope'] == 'standard'
        assert config['goal_execution_scope'] == 'standard'
        prompt = r.calls[-1][3]
        grant_text=s.guidance.grant(result['turn']['id'])
        assert grant_text in prompt
        assert art in prompt and feedback in prompt
        assert 'answer an unrelated follow-up' in prompt
        assert s.guidance.view(tid).status == 'stale'
        after = s.manuscripts.view(cid)
        assert (after['revision'], after['index'], after['status']) == (before['revision'], before['index'], before['status'])
        assert not after['author_content_approved'] and not after['delivery_approved']
        await s.close()
    asyncio.run(case())


def test_single_turn_design_under_inspection_inherits_source_scope(fixture):
    async def case():
        s, r, v, cid, tid, body = await draft_turn(fixture)
        art = design_artifact(s, v)
        inspect = OfferInput(turn_id=tid, grant=s.guidance.grant(tid), kind='clarification',
            question='先只读核对还是继续？', options=[{'id': 'inspect', 'label': '只读核对', 'scope': 'inspect'}])
        receipt = s.guidance.publish(inspect)
        r.hold = False
        await settled(s, tid)
        click = await s.submit(cid, {**body, 'request_key': 'inspect_once', 'text': '只读核对',
            'guidance_selection': {'guidance_id': receipt['guidance_id'], 'option_id': 'inspect'}, 'goal_mode': 'single'})
        r.hold = True
        await accepted(s, click['turn']['id'])
        s.guidance.publish(design_offer(s, click['turn']['id'], art, scope='plan'))
        r.hold = False
        await settled(s, click['turn']['id'])
        assert s.guidance.view(click['turn']['id']).status == 'available'
        result = await s.submit(cid, {**body, 'request_key': 'inspect_design_freeform',
            'text': '补充或调整图件：保持当前设计并说明限制。', 'goal_mode': 'single'})
        await settled(s, result['turn']['id'])
        with s.store.connect() as db:
            context = json.loads(db.execute('SELECT document FROM turn_guidance_context WHERE turn_id=?',
                (result['turn']['id'],)).fetchone()[0])
            config = json.loads(db.execute('SELECT document FROM runtime_configs WHERE digest=?',
                (json.loads(s.store.turn(result['turn']['id'])['document'])['config_digest'],)).fetchone()[0])
        assert context['continuation_scope'] == 'inspection'
        assert config['execution_scope'] == 'inspection' and config['goal_execution_scope'] == 'inspection'
        await s.close()
    asyncio.run(case())


def test_figure_design_validation_and_unanswered_card_stales_after_phase_change(fixture):
    async def case():
        with pytest.raises(ValidationError):
            Offer(kind='figure_design', question='设计', artifact_ids=['art_one'],
                options=[{'id': 'a', 'label': '继续', 'scope': 'continue'}])
        with pytest.raises(ValidationError):
            Offer(kind='figure_design', question='设计', options=[{'id': 'a', 'label': '按当前设计继续', 'scope': 'plan'}])
        s, r, v, cid, tid, body = await draft_turn(fixture)
        art = design_artifact(s, v)
        s.guidance.publish(design_offer(s, tid, art))
        # Review settlement moves the workflow out of draft/preparing before any answer.
        request_review(s, v, cid, tid)
        await finish(s, r, tid)
        assert s.manuscripts.view(cid)['status'] == 'awaiting_review'
        assert s.guidance.view(tid).status == 'stale'
        with pytest.raises(Conflict, match='guidance_not_available'):
            await s.submit(cid, {**body, 'request_key': 'stale_design', 'text': '按当前设计继续',
                'guidance_selection': {'guidance_id': s.guidance.view(tid).id, 'option_id': 'design_continue'}})
        await s.interrupt(tid); await settled(s, tid)
        await s.close()
    asyncio.run(case())
