# Proposal

## Why

The HdmiCecSource Thunder plugin has no OpenSpec capability spec, so its externally observable behavior lives only in the code and the generated `HdmiCecSource.md` API reference. A single spec makes that behavior reviewable and gives future changes a baseline to modify.

## What Changes

- Add one capability spec describing the `org.rdk.HdmiCecSource` plugin as implemented today.
- Cover plugin lifecycle and RDK profile gating, the 13 JSON-RPC methods and 7 notifications, inbound CEC message handling, device discovery and polling, settings persistence and defaults, and power-state and HDMI hot-plug behavior.
- No code, API, or behavior changes.

## Capabilities

### New Capabilities
- `hdmicecsource`: HDMI CEC source plugin behavior, including lifecycle, JSON-RPC API, CEC message handling, device discovery, persisted settings, and power/hot-plug reactions.

### Modified Capabilities

## Impact

- Adds `openspec/specs/hdmicecsource/spec.md` once the change is synced.
- Documentation only; `plugin/` sources and tests are unaffected.
