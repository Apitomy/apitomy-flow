import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import Ajv2020 from 'ajv/dist/2020.js';
import { type JsonObject } from './observations.ts';

/**
 * Test support: validates adapter messages against the shared TCK protocol schema so native tests prove
 * conformance to the language-neutral observation contract rather than to a hand-written expectation.
 */

const CORPUS_ROOT = resolve(import.meta.dirname, '../../conformance/tck/v1');

function readJson(name: string): JsonObject {
    return JSON.parse(readFileSync(resolve(CORPUS_ROOT, name), 'utf8')) as JsonObject;
}

const ajv = new Ajv2020({ strict: false, allErrors: true });
ajv.addSchema(readJson('case.schema.json'));
ajv.addSchema(readJson('protocol.schema.json'));

/**
 * Validates a message against one `$defs` entry of protocol.schema.json.
 *
 * @param definition the `$defs` name, e.g. `observationResponse`
 * @param message the message to check
 * @returns the validation error messages; empty when the message conforms
 */
export function validateMessage(definition: string, message: unknown): string[] {
    const validate = ajv.getSchema(`https://apitomy.io/flow/tck/v1/protocol.schema.json#/$defs/${definition}`);
    if (!validate) throw new Error(`unknown protocol definition ${definition}`);
    return validate(message) ? [] : (validate.errors ?? []).map(error => `${error.instancePath} ${error.message}`);
}

/** Shape of the capability declarations in profiles.json. */
export interface ProfilesFile {
    profiles: Record<string, { capabilities: Record<string, { status: string }> }>;
}

/**
 * Loads profiles.json from the shared corpus.
 *
 * @returns the parsed profiles file
 */
export function loadProfiles(): ProfilesFile {
    return readJson('profiles.json') as unknown as ProfilesFile;
}
