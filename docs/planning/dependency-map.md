# Phase 07 cross-repository dependencies

**2026-12-05 lifecycle delta:** F02/S9 now require a complete Manual journey through review and care readback. F06 requires operation-specific ledgers in each owning Java service. F07 and F08 require multiple distinct customer decisions and external actor refresh. F09/F10 must capture milestone and wait-time evidence. The graph below retains stable feature IDs but its older Booking-only labels denote the first vertical slice, not the final exit.

Arrows show delivery prerequisites. Boxes marked S group already-defined validation spikes. The critical path is a proposed integration sequence. Measured duration and owner availability determine which converging branch finishes last. [Catalog](feature-catalog.md) · [Spike plan](../engineering/spike-plan.md).

```mermaid
flowchart TD
 F01[F01 Python foundation] --> S1[S1 framework and provider smoke]
 S1 --> S23[S2 restart and S3 usage evidence]
 F02[F02 provision isolated environment and seed] --> S9[S9 reset and Manual acceptance for F02]
 F02 --> S4[S4 scoped identity spike]
 S4 --> F03[F03 Gateway and identity]
 S57[S5 and S7 Booking and freshness validation] --> F06[F06 Booking executor]
 F03 --> F06
 S1 --> F04[F04 persisted B read conversation]
 F03 --> F04
 F04 --> F05[F05 shared runtime C and D]
 S23 --> F05
 F06 --> S68[S6 and S8 replay and polling validation]
 S23 --> S68
 S68 --> F07[F07 durable agent resumption]
 F04 --> F07
 F07 --> F08[F08 Android chat and approval]
 F05 -->|B and D integrated acceptance| F08
 S9 --> G2[G2 runtime sign-off]
 F06 --> G2
 F05 --> F09[F09 evidence and export]
 F08 --> F09
 F09 --> F10[F10 runner and scorer]
 F10 --> G2
 G1[G1 formal D-10 decision] --> W[Enable research writes]
 G2 --> W
 W --> R02[R02 both pilots and freeze G3]
 R01[R01 ground truth, ethics, recruitment and capacity] --> R02
 R02 --> R03[R03 both studies and analysis]
```

**Critical path.** F02 → S4/F03 and S5/S7 → F06 converge with F01 → S1 → F04. S2/S3 supply restart and usage evidence for F05 and F07. The joint path continues through S6/S8, F07/F08, F09/F10 and G2. S9 supplies independent Manual/reset proof to G2. G1 can proceed independently and is required at the write gate. R01 can proceed independently and is required at pilot/freeze. R03 depends on both pilots and frozen evidence rules.

**Parallel scope.** Start S4 and reset planning alongside Python foundation. Use controlled fixtures for early S5/S7 and S6/S8 validation when their contract prerequisites are available. F03 is required for integrated acceptance of F04 and F06, while local work can start with validated fixtures. Develop Android presentation, research event schema, participant materials and scorer examples from frozen contracts as available. Use S9 as F02 exit evidence on the provisioned stack. G2 consumes actual isolated engineering validation, which can run under proper test authorization while study write routes remain disabled.

**Failure paths.** A blocked delegated credential, unsettled Provider freshness rule or failed E2E prevents opening research writes. Keep affected work in engineering validation, pursue independent slices and reschedule pilots. Study evidence requires actual HomeCare integration. [Readiness](core-readiness.md) · [Milestones and owners](implementation-roadmap.md).
