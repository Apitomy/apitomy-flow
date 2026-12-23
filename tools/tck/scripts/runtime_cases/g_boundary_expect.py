"""Reviewed expected problem lists for g_boundary cases: slug -> [(profiles, deviationId, problems[, unordered])].

``profiles`` None marks the shared base expectation. Drafted by characterize.py from all three validators and
reviewed against the native test assertions (code, severity and node/edge identity) and validator source.
"""


def p(code, severity, nodeId=None, edgeId=None):
    return {"code": code, "severity": severity, "nodeId": nodeId, "edgeId": edgeId, "field": None}


EXPECT = {
    'null-workflow': [(None, None, [p('INVALID_WORKFLOW', 'error')])],
    'null-node-entry': [(None, None, [p('INVALID_NODE', 'error')])],
    'null-edge-entry': [(None, None, [p('INVALID_EDGE', 'error')])],
    'null-node-and-edge-entries': [(None, None, [p('INVALID_NODE', 'error'), p('INVALID_EDGE', 'error')])],
    'non-object-node-entry': [
        (['java-runtime-v1'], 'raw-json-boundary-decoding', None),
        (['python-runtime-v1', 'browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_NODE', 'error')]),
    ],
    'empty-object-edge-entry': [(None, None, [p('MISSING_EDGE_ID', 'error'), p('MISSING_EDGE_SOURCE', 'error'), p('MISSING_EDGE_TARGET', 'error')])],
    'null-node-type': [(None, None, [p('INVALID_NODE_TYPE', 'error', 'a')])],
    'null-node-id': [(None, None, [p('MISSING_NODE_ID', 'error')])],
    'blank-edge-source': [(None, None, [p('MISSING_EDGE_SOURCE', 'error', None, 'bad')])],
    'literal-inputs-and-host-config': [(None, None, [p('MISSING_START_INPUTS', 'warning', 's')])],
    'nested-action-inputs-list': [(None, None, [p('INVALID_INPUTS_TYPE', 'error', 'a')])],
    'nested-action-outputs-map': [(None, None, [p('INVALID_OUTPUTS_TYPE', 'error', 'a')])],
    'nested-action-null-output': [(None, None, [p('INVALID_OUTPUT_DEFINITION', 'error', 'a')])],
    'nested-action-numeric-output-name': [(None, None, [p('INVALID_OUTPUT_DEFINITION', 'error', 'a')])],
    'nested-start-inputs-map': [(None, None, [p('INVALID_INPUTS_TYPE', 'error', 'a')])],
    'nested-start-null-input': [(None, None, [p('INVALID_INPUT_DEFINITION', 'error', 'a')])],
    'nested-start-string-required': [(None, None, [p('INVALID_INPUT_DEFINITION', 'error', 'a')])],
    'nested-human-task-object-description': [(None, None, [p('INVALID_TASK_DESCRIPTION', 'error', 'a')])],
    'nested-human-task-numeric-title': [(None, None, [p('INVALID_TASK_TITLE', 'error', 'a')])],
    'nested-human-task-numeric-body': [(None, None, [p('INVALID_TASK_BODY', 'error', 'a')])],
    'nested-human-task-assignees-string': [(None, None, [p('INVALID_TASK_ASSIGNEES', 'error', 'a')])],
    'nested-human-task-assignees-numeric-entry': [(None, None, [p('INVALID_TASK_ASSIGNEES', 'error', 'a')])],
    'nested-human-task-options-map': [(None, None, [p('INVALID_OUTPUT_DEFINITION', 'error', 'a')])],
    'nested-human-task-null-option': [(None, None, [p('MALFORMED_OUTPUT_OPTION', 'error', 'a')])],
    'nested-receive-event-match-map': [(None, None, [p('INVALID_MATCH_TYPE', 'error', 'a')])],
    'nested-receive-event-null-match-entry': [(None, None, [p('INVALID_MATCH_TYPE', 'error', 'a')])],
    'nested-wait-numeric-duration': [(None, None, [p('INVALID_WAIT_DURATION', 'error', 'a')])],
    'malformed-root-null': [(None, None, [p('INVALID_WORKFLOW', 'error')])],
    'malformed-root-number': [
        (['java-runtime-v1'], 'raw-json-boundary-decoding', None),
        (['python-runtime-v1', 'browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_WORKFLOW', 'error')]),
    ],
    'malformed-root-boolean': [
        (['java-runtime-v1'], 'raw-json-boundary-decoding', None),
        (['python-runtime-v1', 'browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_WORKFLOW', 'error')]),
    ],
    'malformed-root-string': [
        (['java-runtime-v1'], 'raw-json-boundary-decoding', None),
        (['python-runtime-v1', 'browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_WORKFLOW', 'error')]),
    ],
    'malformed-root-array': [
        (['java-runtime-v1'], 'raw-json-boundary-decoding', None),
        (['python-runtime-v1', 'browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_WORKFLOW', 'error')]),
    ],
    'malformed-root-empty-object': [
        (['java-runtime-v1', 'python-runtime-v1'], 'raw-json-boundary-decoding', [p('MISSING_WORKFLOW_ID', 'error'), p('MISSING_WORKFLOW_NAME', 'error'), p('EMPTY_WORKFLOW', 'error')]),
        (['browser-simulation-v1'], 'raw-json-boundary-decoding', [p('MISSING_WORKFLOW_ID', 'error'), p('MISSING_WORKFLOW_NAME', 'error'), p('INVALID_NODES', 'error'), p('INVALID_EDGES', 'error')]),
    ],
    'malformed-root-object-nodes': [
        (['java-runtime-v1'], 'raw-json-boundary-decoding', None),
        (['python-runtime-v1'], 'raw-json-boundary-decoding', [p('INVALID_WORKFLOW', 'error')]),
        (['browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_NODES', 'error')]),
    ],
    'malformed-root-null-edges': [
        (['java-runtime-v1', 'python-runtime-v1'], 'raw-json-boundary-decoding', [p('EMPTY_WORKFLOW', 'error')]),
        (['browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_EDGES', 'error')]),
    ],
    'malformed-unknown-kind': [
        (['java-runtime-v1'], 'raw-json-boundary-decoding', None),
        (['python-runtime-v1', 'browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_NODE_TYPE', 'error', 'a')]),
    ],
    'malformed-null-node': [(None, None, [p('INVALID_NODE', 'error')])],
    'malformed-null-edge': [(None, None, [p('INVALID_EDGE', 'error')])],
    'malformed-missing-endpoints': [(None, None, [p('MISSING_EDGE_SOURCE', 'error', None, 'bad'), p('MISSING_EDGE_TARGET', 'error', None, 'bad')])],
    'malformed-blank-target': [(None, None, [p('MISSING_EDGE_TARGET', 'error', None, 'sa')])],
    'malformed-numeric-id': [
        (['java-runtime-v1'], 'raw-json-boundary-decoding', [p('INVALID_EDGE_TARGET', 'error', None, 'sa'), p('INVALID_EDGE_SOURCE', 'error', None, 'ae'), p('DISCONNECTED_NODE', 'error', '42'), p('UNREACHABLE_NODE', 'warning', '42')]),
        (['python-runtime-v1', 'browser-simulation-v1'], 'raw-json-boundary-decoding', [p('MISSING_NODE_ID', 'error')]),
    ],
    'malformed-object-name': [
        (['java-runtime-v1', 'python-runtime-v1'], 'raw-json-boundary-decoding', None),
        (['browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_NODE_NAME', 'error', 'a')]),
    ],
    'malformed-array-config': [
        (['java-runtime-v1', 'python-runtime-v1'], 'raw-json-boundary-decoding', None),
        (['browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_NODE_CONFIG', 'error', 'a')]),
    ],
    'malformed-array-inputs': [(None, None, [p('INVALID_INPUTS_TYPE', 'error', 'a')])],
    'malformed-object-outputs': [(None, None, [p('INVALID_OUTPUTS_TYPE', 'error', 'a')])],
    'malformed-null-output': [(None, None, [p('INVALID_OUTPUT_DEFINITION', 'error', 'a')])],
    'malformed-object-output-name': [(None, None, [p('INVALID_OUTPUT_DEFINITION', 'error', 'a')])],
    'malformed-string-required': [(None, None, [p('INVALID_INPUT_DEFINITION', 'error', 's')])],
    'malformed-object-start-inputs': [(None, None, [p('INVALID_INPUTS_TYPE', 'error', 's')])],
    'malformed-null-start-input': [(None, None, [p('INVALID_INPUT_DEFINITION', 'error', 's')])],
    'malformed-object-match': [(None, None, [p('INVALID_MATCH_TYPE', 'error', 'a')])],
    'malformed-null-match-entry': [(None, None, [p('INVALID_MATCH_TYPE', 'error', 'a')])],
    'malformed-numeric-duration': [(None, None, [p('INVALID_WAIT_DURATION', 'error', 'a')])],
    'malformed-object-description': [(None, None, [p('INVALID_TASK_DESCRIPTION', 'error', 'a')])],
    'malformed-null-option': [(None, None, [p('MALFORMED_OUTPUT_OPTION', 'error', 'a')])],
    'malformed-object-option-label': [(None, None, [p('MALFORMED_OUTPUT_OPTION', 'error', 'a')])],
    'malformed-object-options': [(None, None, [p('INVALID_OUTPUT_DEFINITION', 'error', 'a')])],
    'malformed-object-condition': [
        (['java-runtime-v1', 'python-runtime-v1'], 'raw-json-boundary-decoding', None),
        (['browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_EDGE_CONDITION', 'error', None, 'sa')]),
    ],
    'malformed-string-priority': [
        (['java-runtime-v1'], 'raw-json-boundary-decoding', []),
        (['python-runtime-v1'], 'raw-json-boundary-decoding', None),
        (['browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_EDGE_PRIORITY', 'error', None, 'sa')]),
    ],
    'malformed-string-default': [
        (['java-runtime-v1'], 'raw-json-boundary-decoding', []),
        (['python-runtime-v1'], 'raw-json-boundary-decoding', None),
        (['browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_EDGE_DEFAULT', 'error', None, 'sa')]),
    ],
    'malformed-object-label': [
        (['java-runtime-v1', 'python-runtime-v1'], 'raw-json-boundary-decoding', None),
        (['browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_EDGE_LABEL', 'error', None, 'sa')]),
    ],
    'malformed-string-is-timeout': [
        (['java-runtime-v1', 'python-runtime-v1'], 'raw-json-boundary-decoding', None),
        (['browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_EDGE_TIMEOUT', 'error', None, 'sa')]),
    ],
    'malformed-partial-position': [
        (['java-runtime-v1', 'python-runtime-v1'], 'raw-json-boundary-decoding', []),
        (['browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_NODE_POSITION', 'error', 'a')]),
    ],
    'malformed-string-position': [
        (['java-runtime-v1'], 'raw-json-boundary-decoding', None),
        (['python-runtime-v1', 'browser-simulation-v1'], 'raw-json-boundary-decoding', [p('INVALID_NODE_POSITION', 'error', 'a')]),
    ],
    'legitimate-id-constructor': [(None, None, [])],
    'legitimate-id-tostring': [(None, None, [])],
    'legitimate-id-proto': [(None, None, [])],
    'legitimate-id-layout-0': [(None, None, [])],
}
