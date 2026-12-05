"""A new operator decision authorizes two signed reads after unclassified historical returns."""
from unittest.mock import patch
from uuid import uuid4

from control_plane_kit_core.identity import AuthenticatedPrincipal, WorkspaceGrant
from control_plane_kit_core.operations import ControlPlaneServiceRole
from control_plane_kit_core.verification import (
    HttpVerificationEvidence, VerificationCapability, VerificationCompleted, VerificationIdentity, VerificationOutcome,
)
from control_plane_kit_interpreters.probes.http_sample_check import HttpSampleCheckExecutor
from control_plane_kit_operations import ExecutionInvocationConflict

from test_signed_handoff_service import post_worker_command, public_host


async def seed_unclassified_returns(fixture, registration):
    from control_plane_kit_servers_cpk_server.http_sample_composition import _SampleCheckInvocations
    fixture.expire_claim()
    receipt = fixture.approval(fixture.b, fixture.preview(fixture.b))
    recorded = []

    async def historical_sample(executor, value, privates, deadline):
        request = value.request_template
        return VerificationCompleted(VerificationIdentity(request.target.node_id.value,
            request.authority_context.authored_graph_id, value.check.check_id),
            VerificationCapability.HTTP, VerificationOutcome.PASSED, 1, HttpVerificationEvidence(200, 0))

    def legacy_receiver(port):
        def record(permit, verdict):
            port.record_outcome(permit, "returned")
            recorded.append(verdict.identity.check_id)
            if len(recorded) == 2:
                raise ExecutionInvocationConflict()
        return record

    async with public_host(fixture, registration) as first:
        with patch.object(_SampleCheckInvocations, 'record_verification_verdict', property(legacy_receiver)), \
             patch.object(HttpSampleCheckExecutor, '_samples', historical_sample):
            await post_worker_command(first, fixture, receipt, expected_status=409)
        initial = await first.read_both(fixture.marker, focus=True)
    fixture.assertEqual(recorded, ['live', 'ready'])
    fixture.assertEqual(fixture.receiver_calls, [])
    fixture.assertEqual(fixture.ready_calls, [])
    fixture.assertEqual(initial['attempts'][0]['outcome'], None)
    return initial


def install_test_identities(client, fixture):
    authenticate = client.host.verifier.authenticate
    identities = {b'disposable-approver': fixture.approver.principal.identity, b'disposable-worker-c': fixture.c}

    def verify(token):
        if token not in identities:
            return authenticate(token)
        identity = identities[token]
        granted = fixture.resolver.resolve(AuthenticatedPrincipal(identity), fixture.workspace)
        return AuthenticatedPrincipal(identity, (WorkspaceGrant(fixture.workspace, granted.granted_scopes),))
    client.host.verifier.authenticate = verify


async def command(client, path, data, token):
    response = await client.http.post(path, json=data, headers={'Authorization': 'Bearer '+token})
    if response.status_code != 200:
        raise AssertionError(f'{path.rsplit("/",1)[-1]} HTTP {response.status_code}: {response.text[:240]}')
    return response.json()


async def exercise_fresh_observation(fixture, ingress):
    registration = fixture.signed_registration(ingress)
    initial = await seed_unclassified_returns(fixture, registration)
    fixture.expire_claim()
    fixture.signing_actor = fixture.c
    fixture.resolutions.clear()
    marker = fixture.marker
    workspace = '/workspaces/'+fixture.workspace
    activity = workspace+'/runs/'+fixture.run_id
    locator = dict(run_id=fixture.run_id, activity_id=marker.activity_id, attempt=marker.attempt,
                   dispatch_id=marker.invocation_id)
    with fixture.unit_of_work() as uow:
        pins = uow.stores.workspaces.get(fixture.workspace)
    async with public_host(fixture, registration) as client:
        install_test_identities(client, fixture)
        before = await client.read_both(marker)
        proposal = await command(client, workspace+'/health-reobservations/preview',
            dict(**locator, next_worker_id=fixture.c.subject_id), 'valid-token')
        fixture.assertEqual(proposal['status'], 'approval-required')
        receipt = await command(client, workspace+'/health-reobservations/approve',
            dict(**locator, next_worker_identity=fixture.c.descriptor(), proposal_fingerprint=proposal['proposal_fingerprint'],
                 idempotency_key='approve-fresh-signed-live-ready'), 'disposable-approver')
        authorize = dict(authorization_id=receipt['authorization_id'], claim_generation=receipt['next_generation'])
        executed = await command(client, activity+'/reobserve-health', authorize, 'disposable-worker-c')
        after = await client.read_both(marker, focus=True)
    old, new = sorted(after['attempts'], key=lambda a:a['attempt'])
    fixture.assertEqual((old['original_event_id'],old['outcome']), (initial['attempts'][0]['original_event_id'],None))
    fixture.assertEqual(new['attempt'],old['attempt']+1)
    fixture.assertNotEqual(new['original_event_id'],old['original_event_id'])
    fixture.assertEqual(new['status'],'succeeded')
    fixture.assertEqual(fixture.receiver_calls, [('GET',True,200)]*2)
    fixture.assertEqual(fixture.ready_calls,[('/live',False),('/ready',False)])
    fixture.assertEqual(ingress.calls,['/cpk/verification/http']*2)
    fixture.assertCountEqual(fixture.resolutions,['transit','workload']*2)
    async with public_host(fixture, registration) as restarted:
        install_test_identities(restarted, fixture)
        fixture.assertEqual(await command(restarted,activity+'/reobserve-health',authorize,'disposable-worker-c'), executed)
        final = await restarted.read_both(marker,focus=True)
        fixture.assertEqual(final['attempts'],after['attempts'])
        history = await restarted.read_both(marker)
        done = {a['activity_id'] for a in before['activities'] if a['schedule_state']=='succeeded'}
        fixture.assertTrue(done)
        fixture.assertEqual(done,{a['activity_id'] for a in history['activities']
                                  if a['schedule_state']=='succeeded' and a['activity_id']!=marker.activity_id})
        for a in done:
            previous=[item for item in before['attempts'] if item['activity_id']==a]
            fixture.assertEqual(previous,[item for item in history['attempts'] if item['activity_id']==a])
    fixture.assertEqual(len(fixture.receiver_calls),2)
