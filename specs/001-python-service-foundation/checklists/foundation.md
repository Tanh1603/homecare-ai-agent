# Foundation planning checklist – F01

**Purpose** — Review the clarity and completeness of F01 requirements before implementation.

**Created** — 2026-12-02

**Feature** — [Specification](../spec.md) · [Plan](../plan.md)

**Review ownership** — Owner or designated reviewer records requirements-quality acceptance. Checked items represent reviewed criteria, not completed runtime checks.

## Reproducibility and scope

- [x] CHK001 Is the exact interpreter pin specified consistently for local and CI use, with runner artifact evidence and an explicit escalation path if provisioning fails? [FR-001]
- [x] CHK002 Do the requirements distinguish lock creation during implementation from read-only verification, including a stale-lock and incompatible-runtime path? [FR-001, FR-002]
- [x] CHK003 Is every direct dependency justified by an F01 deliverable, including the build backend and dev-only HTTP support? [FR-002, FR-008]
- [x] CHK004 Are future features, committed secrets and cross-repository changes clearly excluded? [FR-007, FR-008]

## Health, TDD and acceptance evidence

- [x] CHK005 Is the exact health response specified as process liveness with zero downstream calls? [FR-003]
- [x] CHK006 Does the plan require a collected HTTP 404 assertion as RED and the same test unchanged as GREEN? [FR-004]
- [x] CHK007 Does startup/shutdown evidence identify the actual child process and dynamic port and fail on a startup error? [FR-003, FR-006]
- [x] CHK008 Do local and CI checks use equivalent locked commands and distinguish a workflow file from a passing run on the accepted SHA? [FR-004, FR-005]
- [x] CHK009 Is clean-checkout acceptance executable from the README and are remote authorization and revision prerequisites documented? [FR-005, FR-006, SC-001–SC-004]

## Notes

The owner approved all nine criteria on 2026-12-02. Runtime acceptance evidence belongs to the implementation tasks.
