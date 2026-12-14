"""New deviations introduced by task 06 runtime cases."""
B = "engine/src/test/java/io/apitomy/flow/engine/"
DEVIATIONS = [
    {"id": "runtime-instance-identity", "kind": "intentional", "profiles": ["java-runtime-v1", "python-runtime-v1"],
     "summary": "Runtime instances carry the caller-supplied instance ID and the workflow ID; the browser SimState has neither, so only runtime variants assert them.",
     "rationale": "Instance identity is a runtime persistence concern (WorkflowInstance wire fields). The simulator is a transient, single-session state and the browser adapter omits both optional checkpoint fields.",
     "sources": [B + "WorkflowEngineStartTest.java:107 (startWorkflowWithCallerProvidedId)",
                 "engine/src/main/java/io/apitomy/flow/model/WorkflowInstance.java",
                 "conformance/tck/v1/README.md (Checkpoint: instanceId and workflowId are optional)"]},
    {"id": "java-container-text-rendering", "kind": "intentional",
     "profiles": ["java-runtime-v1", "python-runtime-v1", "browser-simulation-v1"],
     "summary": "Objects and arrays embedded in human-task titles and bodies render via Java String.valueOf ({a=1, b=x}, [1, two, null]) in Java, and as compact JSON ({\"a\":1,\"b\":\"x\"}) in the browser and Python. Scalars render identically.",
     "rationale": "Design section 6: Python initially follows the browser's compact JSON form for container rendering; Java's map/list text is a presentation difference, not a semantic one. Recorded titles/bodies are preserved verbatim across interchange.",
     "sources": ["engine/src/main/java/io/apitomy/flow/engine/TextTemplate.java:113-123 (String.valueOf)",
                 "engine/src/main/java/io/apitomy/flow/engine/WorkflowEngine.java:377 (title String.valueOf)",
                 "ui/src/simulation/textTemplate.ts:99 (JSON.stringify for objects)",
                 "docs/superpowers/specs/2026-12-14-python-engine-tck-design.md:446-449"]},
]
