# Openspec Coverage Report

Date: 2026-12-22
Specs scanned: `openspec/specs/hdmicecsource/spec.md` (1 spec; `openspec/changes/archive/` is empty)

## Total Score: 87.0 / 100 (previous run: 59.0)

| Category | Weight | Score | Previous |
|---|---|---|---|
| Code to Spec Coverage | 40 | 40.0 | 35.96 |
| Architecture HLA Specification | 10 | 10.0 | 6.0 |
| Performance Specification | 10 | 5.0 | 0.0 |
| External Interface Specification | 10 | 9.0 | 7.0 |
| Security Specification | 10 | 8.0 | 0.0 |
| Versioning & Compatibility Specification | 10 | 7.0 | 4.0 |
| Conformance Testing Automation and Validation | 10 | 8.0 | 6.0 |
| **Total** | **100** | **87.0** | **58.96** |

## Code to Spec Coverage (40 / 40)

Method scope: function definitions in `plugin/*.cpp` (78) plus inline methods with logic in `plugin/*.h` (15), 93 in total. Trivial constructors and destructors in headers are excluded. Methods were found by pattern search rather than a full parser, so counts are approximate.

| Sub-criterion | Weight | Result | Score |
|---|---|---|---|
| Reference Coverage | 20 | 93 / 93 methods = 100% (no `// Spec:` comments found, so Covered Code is the only signal) | 20.00 |
| Spec Existence | 10 | 1 / 1 referenced specs exist in `openspec/specs/` | 10.00 |
| Spec Completeness | 5 | 1 / 1 specs have Overview, Description, Requirements | 5.00 |
| No Orphaned Code | 5 | 93 / 93 methods covered by at least one spec | 5.00 |

### Orphaned code (0 methods)

The 15 methods orphaned in the previous run are now listed in `## Covered Code`:

- `plugin/HdmiCecSourceImplementation.cpp`: `sendKeyPressEvent`, `sendKeyReleaseEvent`, `pingDeviceUpdateList`, `removeAllCecDevices`, `sendUnencryptMsg`, `requestVendorID`, `requestOsdName`, `requestCecDevDetails`.
- `plugin/HdmiCecSource.h`: `Notification::Deactivated`, `Notification::StandbyMessageReceived`.
- `plugin/HdmiCecSourceImplementation.h`: `CECDeviceInfo_2::clear`, `HotPlugJob::Dispatch`, `DSVideoPortNotification::OnResolutionPostChange`, `DSDisplayHotPlugNotification::OnDisplayHDMIHotPlug`, `PowerManagerNotification::OnPowerModeChanged`.

Each is also described in the spec body: device polling and info requests under the existing discovery requirements, key release under the key press requirement, hot-plug and power handlers under their requirements, and a new requirement "Loss of the implementation process deactivates the plugin" for `Deactivated`.

### Missing or mismatched specs

- None. All referenced specs exist.
- The pending change spec `openspec/changes/add-hdmicecsource-spec/specs/hdmicecsource/spec.md` is not templated and is not counted.

## Architecture HLA Specification (10 / 10)

| Sub-criterion | Weight | Score | Note |
|---|---|---|---|
| Presence of HLA spec | 3 | 3 | `## Architecture / Design` section present |
| Clarity of diagrams | 3 | 3 | Mermaid component diagram added |
| Component/module mapping | 2 | 2 | All components and worker threads described |
| Traceability to code | 2 | 2 | Component-to-file and method mapping table added |

## Performance Specification (5 / 10)

| Sub-criterion | Weight | Score | Note |
|---|---|---|---|
| Presence | 3 | 3 | Section with a parameter table |
| Defined metrics | 3 | 2 | Timeouts, retries, intervals and sizes are recorded as implemented; no latency or throughput targets exist |
| Test coverage | 2 | 0 | No performance tests |
| Results & validation | 2 | 0 | No recorded results |

## External Interface Specification (9 / 10)

| Sub-criterion | Weight | Score | Note |
|---|---|---|---|
| Presence of interface spec | 3 | 3 | Present |
| Defined inputs/outputs | 3 | 3 | Parameter, result and error tables for all 13 methods and 7 notifications |
| Documentation completeness | 2 | 1 | Notification parameter names are taken from the C++ interface and not verified against the generated JSON schema |
| Validation/examples | 2 | 2 | Request/response example, `HdmiCECSource_Curl.py`, and a traceability matrix to tests |

## Security Specification (8 / 10)

| Sub-criterion | Weight | Score | Note |
|---|---|---|---|
| Presence | 3 | 3 | Section present |
| Threat model/analysis | 3 | 2 | Trust boundaries and a threat table with mitigations and gaps; not a formal model |
| Security requirements | 2 | 1 | Requirements listed, but gaps remain (OSD name validation, unbounded key queue, file permissions) |
| Validation/testing | 2 | 2 | Invalid-input and failure-path tests listed for L1, L2 and vDevice; no fuzz or penetration testing |

## Versioning & Compatibility Specification (7 / 10)

| Sub-criterion | Weight | Score | Note |
|---|---|---|---|
| Presence | 3 | 3 | Section present |
| Versioning scheme | 3 | 2 | Major.minor.patch API version (currently 1.0.8) and a changelog gate; bump rules are not stated |
| Backward/forward compatibility | 2 | 1 | CEC 1.4 reporting and default write-back for missing settings keys; no forward-compatibility statement |
| Migration/upgrade path | 2 | 1 | Only the default write-back behavior |

## Conformance Testing Automation and Validation (8 / 10)

| Sub-criterion | Weight | Score | Note |
|---|---|---|---|
| Presence of conformance tests | 3 | 3 | L1 (92), L2 (58) and vDevice (33) tests |
| Test coverage | 3 | 2 | Requirement-to-test matrix added; gaps listed (deactivation, observer registration, hot-plug and power in L2/vDevice) |
| Test documentation | 2 | 2 | How-to-run section links `Tests/README.md` and `Tests/vDeviceTests/README.txt.txt` |
| Validation results | 2 | 1 | L1 and L2 workflows generate coverage reports; no pass criteria or vDevice results are recorded |

## Remaining improvements

1. Add performance targets (for example device discovery latency) and tests for them to raise Performance above 5.
2. Resolve the security gaps: validate `setOSDName`, bound the key press queue, catch exceptions in `threadSendKeyEvent`, and define settings file permissions.
3. Verify notification parameter names against the generated JSON-RPC schema.
4. State the version bump rules and define a migration path for `/opt/persistent/ds/cecData_2.json`.
5. Add tests for deactivation, observer register/unregister, and hot-plug and power behavior in L2 and vDevice, and record vDevice results.
6. Template the pending change spec after it is archived so it is included in coverage.
