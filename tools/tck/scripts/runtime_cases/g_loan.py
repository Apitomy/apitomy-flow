from lib import *

L = "LoanApprovalEndToEndTest"
REQ = ["runtime-host-v1", "runtime-events-v1", "runtime-wire-v1"]
DESCRIPTION = "Review the applicant's credit data and approve or reject the loan."


def loan_wf():
    return wf([start(inputs=[inp("applicantName"), inp("loanAmount", "number"), inp("annualIncome", "number")]),
               action("credit-check", "credit-check",
                      inputs={"Loan Amount": "context.loanAmount", "Annual Income": "context.annualIncome"},
                      outputs=[inp("creditScore", "number"), inp("debtToIncomeRatio", "number")]),
               human("manual-review", description=DESCRIPTION,
                     inputs={"Applicant": "context.applicantName", "Loan Amount": "context.loanAmount",
                             "Credit Score": "context.creditScore", "Debt-to-Income Ratio": "context.debtToIncomeRatio"},
                     outputs=[inp("approved", "boolean"), inp("reviewNotes", "string", False), inp("loanId", "string", False)]),
               receive("await-funding", "funding-confirmed", match=["event.loanId == context.loanId"],
                       outputs=[{"contextKey": "fundingReference", "expression": "event.fundingReference"}]),
               action("disburse-loan", "disburse-loan",
                      inputs={"Applicant": "context.applicantName", "Loan Amount": "context.loanAmount",
                              "Funding Reference": "context.fundingReference"},
                      outputs=[inp("disbursementConfirmation")]),
               action("send-rejection", "send-rejection",
                      inputs={"Applicant": "context.applicantName", "Credit Score": "context.creditScore"},
                      outputs=[inp("rejectionReason")]),
               end("approved"), end("rejected")],
              [edge("e1", "start", "credit-check"), edge("e2", "credit-check", "manual-review"),
               edge("e3", "manual-review", "await-funding", "context.approved == true", 1),
               edge("e4", "manual-review", "send-rejection", default=True),
               edge("e5", "await-funding", "disburse-loan"), edge("e6", "disburse-loan", "approved"),
               edge("e7", "send-rejection", "rejected")], "loan-wf")


def cases():
    cs = []
    funding = {"type": "funding-confirmed", "loanId": "LOAN-2026-0042", "fundingReference": "WIRE-12345"}
    wrong = dict(funding, loanId="LOAN-OTHER", fundingReference="WIRE-99999")
    review = {"approved": True, "reviewNotes": "Good income-to-loan ratio, approved for standard terms",
              "loanId": "LOAN-2026-0042"}
    confirmation = "Disbursed $50000 to Alice Johnson via WIRE-12345"
    cs.append(case(
        "lifecycle.loan.approved-end-to-end-with-persistence",
        REQ,
        [cmd_start(loan_wf(), {"applicantName": "Alice Johnson", "loanAmount": 50000, "annualIncome": 120000}),
         cmd_info("noEventYet", "receive-event"), cmd_info("review", "human-task"),
         {"id": "persist1", "op": "roundTrip"}, cmd_complete("approve", None, output=review),
         {"id": "persist2", "op": "roundTrip"}, cmd_info("funding", "receive-event"), cmd_info("noTask", "human-task"),
         cmd_match("wrongEvent", wrong), cmd_match("fundingEvent", funding), cmd_complete("fund", None, output=funding)],
        flat(status("start", "waiting"), eq("start", "/state/currentNodeId", "manual-review"),
             eq("start", "/executorCalls", [{"actionType": "credit-check", "nodeId": "credit-check",
                                             "inputs": {"Loan Amount": 50000, "Annual Income": 120000},
                                             "response": "result"}]),
             has("start", "/state/context", {"creditScore": 240, "debtToIncomeRatio": 0.42}),
             eq("noEventYet", "/info", None),
             eq("review", "/info/nodeId", "manual-review"), eq("review", "/info/description", DESCRIPTION),
             eq("review", "/info/inputs", {"Applicant": "Alice Johnson", "Loan Amount": 50000, "Credit Score": 240,
                                           "Debt-to-Income Ratio": 0.42}),
             length("review", "/info/outputs", 3),
             has("review", "/info/outputs/0", {"name": "approved", "type": "boolean", "required": True}),
             status("persist1", "waiting"),
             status("approve", "waiting"), eq("approve", "/state/currentNodeId", "await-funding"), calls("approve", 0),
             has("funding", "/info", {"nodeId": "await-funding", "eventType": "funding-confirmed",
                                      "matchExpressions": ["event.loanId == context.loanId"]}),
             eq("noTask", "/info", None), eq("wrongEvent", "/matched", False), eq("fundingEvent", "/matched", True),
             status("fund", "completed"), eq("fund", "/state/currentNodeId", "approved"),
             eq("fund", "/executorCalls", [{"actionType": "disburse-loan", "nodeId": "disburse-loan",
                                            "inputs": {"Applicant": "Alice Johnson", "Loan Amount": 50000,
                                                       "Funding Reference": "WIRE-12345"}, "response": "result"}]),
             eq("fund", "/state/context", {"applicantName": "Alice Johnson", "loanAmount": 50000, "annualIncome": 120000,
                                           "creditScore": 240, "debtToIncomeRatio": 0.42, "approved": True,
                                           "reviewNotes": "Good income-to-loan ratio, approved for standard terms",
                                           "loanId": "LOAN-2026-0042", "fundingReference": "WIRE-12345",
                                           "disbursementConfirmation": confirmation}),
             visits("fund", ["start", "credit-check", "manual-review", "await-funding", "disburse-loan", "approved"]),
             eq("fund", "/state/history/1/output", {"creditScore": 240, "debtToIncomeRatio": 0.42}),
             eq("fund", "/state/history/2/output", review),
             eq("fund", "/state/history/3/output", {"fundingReference": "WIRE-12345"}),
             eq("fund", "/state/history/4/output", {"disbursementConfirmation": confirmation})),
        description="A scripted host plays the credit, disbursement and rejection services; delivered inputs prove data flows from start inputs, the review and the event, across wire round trips.",
        host={"executors": {"credit-check": script(result("completed", {"creditScore": 240, "debtToIncomeRatio": 0.42})),
                            "disburse-loan": script(result("completed", {"disbursementConfirmation": confirmation}))}},
        provenance=[src(L, "loanApproved"), src(L, "getHumanTaskInfoReturnsNullForNonHumanTask"),
                    src(L, "getReceiveEventInfoReturnsNullForHumanTask")]))
    reason = "Bob Smith denied: credit score 22 below threshold"
    cs.append(case(
        "lifecycle.loan.rejected-takes-default-edge",
        REQ,
        [cmd_start(loan_wf(), {"applicantName": "Bob Smith", "loanAmount": 200000, "annualIncome": 45000}),
         {"id": "persist", "op": "roundTrip"},
         cmd_complete("reject", None, output={"approved": False, "reviewNotes": "Debt-to-income ratio too high"}),
         cmd_info("human", "human-task"), cmd_info("event", "receive-event"), cmd_info("wait", "wait")],
        flat(status("start", "waiting"), has("start", "/state/context", {"creditScore": 22, "debtToIncomeRatio": 4.44}),
             status("reject", "completed"), eq("reject", "/state/currentNodeId", "rejected"),
             eq("reject", "/executorCalls", [{"actionType": "send-rejection", "nodeId": "send-rejection",
                                              "inputs": {"Applicant": "Bob Smith", "Credit Score": 22},
                                              "response": "result"}]),
             has("reject", "/state/context", {"rejectionReason": reason}),
             visits("reject", ["start", "credit-check", "manual-review", "send-rejection", "rejected"]),
             eq("reject", "/state/history/3/edgeId", "e4"),
             eq("human", "/info", None), eq("event", "/info", None), eq("wait", "/info", None)),
        host={"executors": {"credit-check": script(result("completed", {"creditScore": 22, "debtToIncomeRatio": 4.44})),
                            "send-rejection": script(result("completed", {"rejectionReason": reason}))}},
        provenance=[src(L, "loanRejected"), src(L, "getWaitInfoReturnsNullForCompletedInstance")]))
    cs.append(case(
        "lifecycle.loan.missing-required-input-is-rejected",
        ["runtime-host-v1"], [cmd_start(loan_wf(), {"applicantName": "Test"})],
        [has("start", "/error", {"category": "invalid-argument"}), absent("start", "/state"), calls("start", 0)],
        provenance=[src(L, "missingRequiredInputThrows")]))
    cs.append(case(
        "lifecycle.loan.missing-required-action-output-fails",
        ["runtime-host-v1"],
        [cmd_start(loan_wf(), {"applicantName": "Test", "loanAmount": 1000, "annualIncome": 50000})],
        [status("start", "failed"),
         has("start", "/callbacks/4/error", {"category": "workflow-error", "phase": "output-validation",
                                             "nodeId": "credit-check"}),
         eq("start", "/executorCalls/0/inputs", {"Loan Amount": 1000, "Annual Income": 50000})],
        host={"executors": {"credit-check": script(result("completed", {}))}, "listeners": [{"name": "audit"}]},
        provenance=[src(L, "missingRequiredOutputFailsWorkflow")]))
    return cs
