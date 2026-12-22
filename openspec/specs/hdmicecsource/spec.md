# hdmicecsource Specification

## Overview

Defines the behavior of the `org.rdk.HdmiCecSource` Thunder plugin, which lets an RDK set-top box act as an HDMI CEC source: discovering CEC devices, exchanging CEC messages, and exposing control and events over JSON-RPC.

## Description

The plugin is a Thunder (WPEFramework) plugin that activates only on an RDK STB profile. It enables CEC according to a persisted setting, discovers devices on the CEC bus by polling, answers identity and routing queries from other devices, forwards received standby and key messages as notifications, and reacts to HDMI hot-plug and power-state changes. Control and observation are exposed through 13 JSON-RPC methods and 7 notifications. This spec describes the plugin as implemented today.

## Requirements

### Requirement: Plugin activation is limited to the STB profile
The plugin SHALL activate only on an RDK STB profile. On a TV or unrecognized profile, activation SHALL return the text "Not supported" and no CEC functionality SHALL be provided.

#### Scenario: Activation on an STB profile
- **WHEN** the plugin is activated on an STB profile
- **THEN** activation succeeds and the JSON-RPC methods and notifications become available

#### Scenario: Activation on a TV or unknown profile
- **WHEN** the plugin is activated on a TV profile or when the profile cannot be determined
- **THEN** activation returns "Not supported"

### Requirement: Plugin is registered under a fixed callsign
The plugin SHALL be exposed with callsign `org.rdk.HdmiCecSource`, and SHALL NOT start automatically with the framework unless configured to.

#### Scenario: Default configuration
- **WHEN** the plugin is deployed with its default configuration
- **THEN** its callsign is `org.rdk.HdmiCecSource` and autostart is false

### Requirement: CEC state at startup follows the persisted setting
On activation the plugin SHALL enable CEC when the persisted enabled setting is true and SHALL leave CEC disabled otherwise.

#### Scenario: Persisted setting is enabled
- **WHEN** the plugin activates and the persisted enabled setting is true
- **THEN** CEC is enabled and `getEnabled` returns true

#### Scenario: Persisted setting is disabled
- **WHEN** the plugin activates and the persisted enabled setting is false
- **THEN** CEC stays disabled and `getEnabled` returns false

### Requirement: Deactivation reports active source as false
On deactivation the plugin SHALL emit `onActiveSourceStatusUpdated` with status false to registered observers, then release CEC resources.

#### Scenario: Plugin deactivated
- **WHEN** the plugin is deactivated
- **THEN** observers receive `onActiveSourceStatusUpdated` with status false

### Requirement: Loss of the implementation process deactivates the plugin
When the remote connection hosting the implementation is deactivated, the plugin SHALL submit a deactivation of itself to the framework with a failure reason.

#### Scenario: Implementation process terminates
- **WHEN** the remote connection whose id matches the plugin's connection id is deactivated
- **THEN** the plugin is deactivated by the framework with reason FAILURE

### Requirement: Enabling CEC announces the source on the bus
When CEC is enabled, the plugin SHALL open a CEC connection, send a power status request to the TV, broadcast a request for the active source, and broadcast its vendor ID. The plugin SHALL treat itself as not the active source afterwards.

#### Scenario: CEC enabled successfully
- **WHEN** CEC transitions from disabled to enabled
- **THEN** the plugin sends GiveDevicePowerStatus to the TV, broadcasts RequestActiveSource and DeviceVendorID, and `getActiveSourceStatus` returns false

#### Scenario: Enable requested while already enabled
- **WHEN** `setEnabled` with true is called while CEC is already enabled
- **THEN** no additional CEC initialization occurs and the call succeeds

### Requirement: CEC initialization failure leaves CEC disabled
If opening the CEC connection or sending the initial messages fails, the plugin SHALL release the partially acquired resources and leave CEC disabled.

#### Scenario: Connection cannot be opened
- **WHEN** enabling CEC fails while opening the connection or sending initial messages
- **THEN** CEC remains disabled and `getEnabled` returns false

### Requirement: Disabling CEC clears the device list
When CEC is disabled, the plugin SHALL stop CEC activity, close the connection, and remove all known devices, emitting `onDeviceRemoved` for each.

#### Scenario: CEC disabled with known devices
- **WHEN** CEC is disabled while devices are known
- **THEN** `onDeviceRemoved` is emitted for each known device and `getDeviceList` returns no devices

### Requirement: setEnabled controls and persists the CEC enabled state
`setEnabled` SHALL enable or disable CEC and SHALL persist the requested value so it applies on the next activation. On success it SHALL return success true.

#### Scenario: Disable CEC
- **WHEN** `setEnabled` is called with `enabled` false
- **THEN** CEC is disabled, the setting is persisted as false, and the result has `success` true

#### Scenario: Enable CEC
- **WHEN** `setEnabled` is called with `enabled` true
- **THEN** CEC is enabled, the setting is persisted as true, and the result has `success` true

### Requirement: getEnabled reports the runtime CEC state
`getEnabled` SHALL return whether CEC is currently enabled, with `success` true.

#### Scenario: Query after enabling
- **WHEN** `getEnabled` is called while CEC is running
- **THEN** the result has `enabled` true and `success` true

### Requirement: OTP enabled setting is persisted
`setOTPEnabled` SHALL store and persist the One-Touch Play enabled flag, and `getOTPEnabled` SHALL return it. The flag SHALL default to true.

#### Scenario: Disable OTP
- **WHEN** `setOTPEnabled` is called with `enabled` false
- **THEN** `getOTPEnabled` returns `enabled` false, also after the plugin restarts

### Requirement: OSD name is configurable and persisted
`setOSDName` SHALL set and persist the OSD name used when other devices request it, and `getOSDName` SHALL return the current name. The default name SHALL be "TV Box".

#### Scenario: Set OSD name
- **WHEN** `setOSDName` is called with `name` "My CEC Source"
- **THEN** `getOSDName` returns "My CEC Source" and CEC devices requesting the OSD name receive it

### Requirement: Vendor ID is configurable and persisted
`setVendorId` SHALL accept a hexadecimal vendor ID string, apply and persist it, and `getVendorId` SHALL return the current vendor ID as a string. The default SHALL be 0x0019FB.

#### Scenario: Set a valid vendor ID
- **WHEN** `setVendorId` is called with a valid hexadecimal string
- **THEN** the call succeeds and `getVendorId` reflects the new value

#### Scenario: Set an empty vendor ID
- **WHEN** `setVendorId` is called with an empty string
- **THEN** the call fails with a general error and `success` false, and the vendor ID is unchanged

#### Scenario: Set a malformed vendor ID
- **WHEN** `setVendorId` is called with a string that is not valid hexadecimal or is out of range
- **THEN** the vendor ID falls back to the default 0x0019FB and the call succeeds

### Requirement: Settings are persisted with defaults
The plugin SHALL persist enabled, OTP enabled, OSD name, and vendor ID in `/opt/persistent/ds/cecData_2.json` under the keys `cecEnabled`, `cecOTPEnabled`, `cecOSDName`, and `cecVendorId` respectively. When the file or a key is missing, the plugin SHALL use the defaults (enabled true, OTP enabled true, OSD name "TV Box", vendor ID 0x0019FB) and SHALL write them to the file.

#### Scenario: Settings file absent
- **WHEN** the plugin activates and the settings file does not exist
- **THEN** the file is created with the default values and CEC is enabled

#### Scenario: Settings file missing a key
- **WHEN** the settings file exists but lacks one of the keys
- **THEN** the default for that key is applied and written back, and the other keys keep their stored values

### Requirement: getDeviceList returns the known CEC devices
`getDeviceList` SHALL trigger a device poll and return `numberofdevices` and a `deviceList` where each entry has `logicalAddress`, `vendorID`, and `osdName`, with `success` true. It SHALL return only devices currently marked present.

#### Scenario: Devices present
- **WHEN** `getDeviceList` is called while two devices are present
- **THEN** `numberofdevices` is 2 and `deviceList` has two entries

#### Scenario: CEC disabled
- **WHEN** `getDeviceList` is called while CEC is disabled
- **THEN** `numberofdevices` is 0 and `deviceList` is empty

### Requirement: Device presence is discovered by polling
While CEC is enabled, the plugin SHALL poll logical addresses 0 to 14 other than its own. A device that acknowledges SHALL be added; a previously present device that does not acknowledge SHALL be removed. Polling SHALL be suspended in deep sleep.

#### Scenario: New device acknowledges poll
- **WHEN** a poll to an absent logical address is acknowledged
- **THEN** the device is added and `onDeviceAdded` is emitted with its logical address

#### Scenario: Present device stops acknowledging
- **WHEN** a poll to a previously present device is not acknowledged
- **THEN** the device is removed and `onDeviceRemoved` is emitted with its logical address

### Requirement: Added devices are queried for vendor ID and OSD name
When a device is added, the plugin SHALL request its vendor ID and OSD name, and SHALL retry unanswered requests up to 5 times at about 2 second intervals.

#### Scenario: Device answers the queries
- **WHEN** a newly added device returns its vendor ID and OSD name
- **THEN** the cached device entry holds those values and `onDeviceInfoUpdated` is emitted when a value changed

### Requirement: Device lifecycle notifications are emitted once per change
The plugin SHALL emit `onDeviceAdded` only when a device becomes present, `onDeviceRemoved` only when it becomes absent, and `onDeviceInfoUpdated` only when its vendor ID or OSD name changes. Each carries the device `logicalAddress`.

#### Scenario: Duplicate evidence for a present device
- **WHEN** a message arrives from a device that is already present
- **THEN** `onDeviceAdded` is not emitted again

#### Scenario: Invalid logical address
- **WHEN** the logical address is unregistered or out of range
- **THEN** no device is added or removed

### Requirement: Standby message can be sent to all devices
`sendStandbyMessage` SHALL broadcast a CEC Standby message when CEC is enabled and return `success` true.

#### Scenario: CEC enabled
- **WHEN** `sendStandbyMessage` is called while CEC is enabled
- **THEN** a Standby message is broadcast and `success` is true

#### Scenario: CEC disabled
- **WHEN** `sendStandbyMessage` is called while CEC is disabled
- **THEN** nothing is sent, the call fails with a general error, and `success` is false

### Requirement: One-Touch Play wakes the TV and claims active source
`performOTPAction` SHALL, when CEC and OTP are both enabled, send ImageViewOn to the TV, broadcast ActiveSource with the plugin's physical address, mark the plugin as the active source, and request the TV power status.

#### Scenario: OTP performed
- **WHEN** `performOTPAction` is called with CEC and OTP enabled
- **THEN** ImageViewOn is sent to the TV, ActiveSource is broadcast, `getActiveSourceStatus` returns true, and `success` is true

#### Scenario: OTP or CEC disabled
- **WHEN** `performOTPAction` is called while CEC or OTP is disabled
- **THEN** nothing is sent, the call fails with a general error, and `success` is false

### Requirement: Key presses can be sent to a CEC device
`sendKeyPressEvent` SHALL queue a UserControlPressed followed by UserControlReleased to the given logical address for supported key codes. Supported codes are volume up (0x41), volume down (0x42), mute (0x43), up (0x01), down (0x02), left (0x03), right (0x04), select (0x00), home (0x09), back (0x0D), and digits 0 to 9 (0x20 to 0x29).

#### Scenario: Supported key
- **WHEN** `sendKeyPressEvent` is called with a valid logical address and a supported key code
- **THEN** the call returns `success` true and the device receives a key press followed by a key release

#### Scenario: Invalid logical address
- **WHEN** `sendKeyPressEvent` is called with a logical address above 15
- **THEN** the call fails with a general error and `success` is false

#### Scenario: Unsupported key code
- **WHEN** `sendKeyPressEvent` is called with a key code not in the supported set
- **THEN** the call fails with a not-supported error and `success` is false

### Requirement: Key events are sent in order and not while in deep sleep
Queued key presses SHALL be sent in the order received, and sending SHALL be paused while the device is in deep sleep.

#### Scenario: Several keys queued
- **WHEN** two supported keys are sent in quick succession
- **THEN** the first key's press and release are sent before the second's

### Requirement: Active source status is tracked
`getActiveSourceStatus` SHALL return whether the plugin is currently the active source, with `success` true. The status SHALL be true only after an ActiveSource, RoutingChange, RoutingInformation, or SetStreamPath that targets the plugin's physical address, or after a successful OTP action.

#### Scenario: Another device becomes active source
- **WHEN** an ActiveSource message arrives with a different physical address
- **THEN** `getActiveSourceStatus` returns false and `onActiveSourceStatusUpdated` is emitted with status false

#### Scenario: Routing targets this device
- **WHEN** RoutingChange, RoutingInformation, or SetStreamPath targets the plugin's physical address
- **THEN** `getActiveSourceStatus` returns true and `onActiveSourceStatusUpdated` is emitted with status true

### Requirement: Active source requests are answered only when active
On receiving RequestActiveSource, the plugin SHALL broadcast ActiveSource with its physical address only when it is the active source.

#### Scenario: Plugin is active source
- **WHEN** RequestActiveSource is received while the plugin is the active source
- **THEN** ActiveSource is broadcast

#### Scenario: Plugin is not active source
- **WHEN** RequestActiveSource is received while the plugin is not the active source
- **THEN** no message is sent

### Requirement: Identity queries from other devices are answered
The plugin SHALL answer GetCECVersion with CEC version 1.4 to the requester, GiveOSDName with its OSD name to the requester (except when the requester is the unregistered address), GivePhysicalAddress with a broadcast ReportPhysicalAddress, GiveDeviceVendorID with a broadcast DeviceVendorID, and GiveDevicePowerStatus with its power status to the requester.

#### Scenario: Vendor ID query
- **WHEN** GiveDeviceVendorID is received
- **THEN** the plugin broadcasts DeviceVendorID with the configured vendor ID

#### Scenario: OSD name query from an unregistered address
- **WHEN** GiveOSDName is received from the unregistered address
- **THEN** no reply is sent

### Requirement: Own power status follows the device power state
The power status reported to other devices SHALL be "on" when the device power state is ON and "standby" otherwise.

#### Scenario: Device in standby
- **WHEN** GiveDevicePowerStatus is received while the device is not in the ON power state
- **THEN** ReportPowerStatus carries the standby status

### Requirement: Unsupported CEC commands are aborted
When an Abort command is received from a non-broadcast sender, the plugin SHALL reply with FeatureAbort using abort reason 4. FeatureAbort and Polling messages SHALL require no reply.

#### Scenario: Abort from a directed sender
- **WHEN** Abort is received from a specific logical address
- **THEN** FeatureAbort with reason 4 is sent to that address

#### Scenario: Abort from broadcast
- **WHEN** Abort is received from the broadcast address
- **THEN** no reply is sent

### Requirement: Peer information messages update the device cache
On ReportPhysicalAddress, CECVersion, or ReportPowerStatus from a device, the plugin SHALL ensure the device is marked present. On SetOSDName or DeviceVendorID, the plugin SHALL update the cached value and emit `onDeviceInfoUpdated` only when the value changed.

#### Scenario: OSD name changes
- **WHEN** SetOSDName arrives with a name different from the cached one
- **THEN** the cache is updated and `onDeviceInfoUpdated` is emitted

#### Scenario: OSD name unchanged
- **WHEN** SetOSDName arrives with the cached name
- **THEN** `onDeviceInfoUpdated` is not emitted

### Requirement: Received standby and key messages are forwarded as notifications
The plugin SHALL emit `standbyMessageReceived` on a CEC Standby, `onKeyPressEvent` with `logicalAddress` and `keyCode` on UserControlPressed, and `onKeyReleaseEvent` with `logicalAddress` on UserControlReleased.

#### Scenario: Standby received
- **WHEN** a Standby message arrives from logical address 0
- **THEN** `standbyMessageReceived` is emitted with `logicalAddress` 0

#### Scenario: Key pressed on remote device
- **WHEN** UserControlPressed arrives from a device
- **THEN** `onKeyPressEvent` is emitted with that device's `logicalAddress` and the key code

### Requirement: Notification observers can register and unregister
The plugin SHALL deliver notifications to every registered observer, and SHALL ignore a duplicate registration of the same observer.

#### Scenario: Duplicate registration
- **WHEN** the same observer registers twice
- **THEN** it receives each notification once

#### Scenario: Unregistering an unknown observer
- **WHEN** an observer that is not registered is unregistered
- **THEN** the call succeeds, an error is logged, and the observer list is unchanged

### Requirement: HDMI hot-plug connection refreshes the bus identity
On an HDMI connect event, the plugin SHALL refresh its physical and logical addresses, determine from the connected display's EDID whether it is an LG TV, and broadcast ReportPhysicalAddress and DeviceVendorID. When an LG TV is detected the LG vendor ID 0x00E091 SHALL be used instead of the configured vendor ID.

#### Scenario: Non-LG display connected
- **WHEN** an HDMI connect event occurs and the display is not an LG TV
- **THEN** ReportPhysicalAddress and DeviceVendorID with the configured vendor ID are broadcast

#### Scenario: LG TV connected
- **WHEN** an HDMI connect event occurs and the EDID manufacturer bytes are 0x1E 0x6D
- **THEN** DeviceVendorID is broadcast with vendor ID 0x00E091

### Requirement: HDMI hot-plug disconnection clears active source
On an HDMI disconnect event, the plugin SHALL set the active source status to false and emit `onActiveSourceStatusUpdated` with status false.

#### Scenario: HDMI cable removed
- **WHEN** an HDMI disconnect event occurs while the plugin is the active source
- **THEN** `getActiveSourceStatus` returns false and `onActiveSourceStatusUpdated` is emitted with status false

### Requirement: Power state changes affect CEC behavior
When the device power state changes to ON, the plugin SHALL, if CEC is enabled and a logical address is allocated, re-broadcast ReportPhysicalAddress and DeviceVendorID, request the TV power status, and trigger a device poll. For other power states it SHALL report standby power status. In deep sleep, polling, device updates, and key sending SHALL be suspended.

#### Scenario: Device wakes
- **WHEN** the power state changes to ON while CEC is enabled
- **THEN** the plugin re-broadcasts its physical address and vendor ID and requests the TV power status

#### Scenario: Device enters deep sleep
- **WHEN** the power state changes to deep sleep
- **THEN** CEC polling and key sending are paused until the state changes

## Architecture / Design
- `HdmiCecSource` (plugin proxy): implements `PluginHost::IPlugin` and `PluginHost::JSONRPC`; activates the out-of-process implementation (root object `HdmiCecSourceImplementation`, 5000 ms activation timeout), registers a notification sink, and relays notifications to JSON-RPC subscribers.
- `HdmiCecSourceImplementation`: implements `Exchange::IHdmiCecSource` and `Exchange::IConfiguration`; owns the CEC connection, the 16-entry device cache, persisted settings, and worker threads.
- `HdmiCecSourceFrameListener` and `HdmiCecSourceProcessor`: decode inbound CEC frames and handle each supported CEC message type.
- Worker threads: device polling (`threadRun`), device info update/retry (`threadUpdateCheck`), and ordered key sending (`threadSendKeyEvent`).
- Integrations: PowerManager (power-mode notifications) and DeviceSettings (HDMI hot-plug and display/EDID queries).

### Component diagram
```mermaid
flowchart LR
    Client[JSON-RPC client] -->|org.rdk.HdmiCecSource.*| Proxy[HdmiCecSource plugin proxy]
    Proxy -->|COM-RPC IHdmiCecSource| Impl[HdmiCecSourceImplementation]
    Impl -->|INotification events| Proxy
    Proxy -->|JSON-RPC notifications| Client
    Impl --> Listener[HdmiCecSourceFrameListener]
    Listener --> Processor[HdmiCecSourceProcessor]
    Impl --> Poll[threadRun: device polling]
    Impl --> Update[threadUpdateCheck: vendor ID and OSD name requests]
    Impl --> Keys[threadSendKeyEvent: key queue]
    Impl <-->|libccec Connection| Bus[HDMI CEC bus]
    PM[PowerManager] -->|OnPowerModeChanged| Impl
    DS[DeviceSettings] -->|HDMI hot-plug, EDID| Impl
    Impl <--> Store[(cecData_2.json)]
```

### Component to code mapping
| Component | Source | Key methods |
|---|---|---|
| Plugin proxy | `plugin/HdmiCecSource.cpp`, `plugin/HdmiCecSource.h` | `Initialize`, `Deinitialize`, `Deactivated`, `Notification::On*` |
| Implementation: JSON-RPC/COM-RPC API | `plugin/HdmiCecSourceImplementation.cpp` | `SetEnabled`, `GetEnabled`, `SetOTPEnabled`, `GetOTPEnabled`, `SetOSDName`, `GetOSDName`, `SetVendorId`, `GetVendorId`, `GetDeviceList`, `SendStandbyMessage`, `PerformOTPAction`, `SendKeyPressEvent`, `GetActiveSourceStatus`, `Register`, `Unregister` |
| Implementation: CEC lifecycle | `plugin/HdmiCecSourceImplementation.cpp` | `CECEnable`, `CECDisable`, `setEnabledInternal`, `loadSettings`, `removeAllCecDevices`, `getPhysicalAddress`, `getLogicalAddress` |
| Inbound CEC handling | `plugin/HdmiCecSourceImplementation.cpp` | `HdmiCecSourceFrameListener::notify`, `HdmiCecSourceProcessor::process` |
| Device discovery | `plugin/HdmiCecSourceImplementation.cpp` | `threadRun`, `pingDeviceUpdateList`, `addDevice`, `removeDevice`, `threadUpdateCheck`, `requestCecDevDetails`, `requestVendorID`, `requestOsdName`, `sendUnencryptMsg` |
| Key sending | `plugin/HdmiCecSourceImplementation.cpp` | `threadSendKeyEvent`, `sendKeyPressEvent`, `sendKeyReleaseEvent`, `getUIKeyCode` |
| Device info cache | `plugin/HdmiCecSourceImplementation.h` | `CECDeviceInfo_2::update`, `CECDeviceInfo_2::clear` |
| Power and hot-plug | `plugin/HdmiCecSourceImplementation.cpp`, `plugin/HdmiCecSourceImplementation.h` | `onPowerModeChanged`, `resumeCecStack`, `onHdmiHotPlug`, `dispatchEvent`, `Dispatch`, `HotPlugJob::Dispatch`, `DSDisplayHotPlugNotification::OnDisplayHDMIHotPlug`, `DSVideoPortNotification::OnResolutionPostChange`, `PowerManagerNotification::OnPowerModeChanged` |
| Notification fan-out | `plugin/HdmiCecSourceImplementation.cpp` | `sendDeviceUpdateInfo`, `sendActiveSourceEvent`, `SendStandbyMsgEvent`, `SendKeyPressMsgEvent`, `SendKeyReleaseMsgEvent` |
| Plugin configuration | `plugin/HdmiCecSource.conf.in`, `plugin/HdmiCecSource.config` | callsign `org.rdk.HdmiCecSource`, autostart false, root object locator |

## External Interfaces
Methods are invoked as `org.rdk.HdmiCecSource.<method>`. Every method result carries `success` (boolean). Parameter and result names are taken from the implementation and the L2 tests.

### JSON-RPC methods (13)
| Method | Params | Result | Errors |
|---|---|---|---|
| `setEnabled` | `enabled`: boolean | `success` | none defined |
| `getEnabled` | none | `enabled`: boolean, `success` | none defined |
| `setOTPEnabled` | `enabled`: boolean | `success` | none defined |
| `getOTPEnabled` | none | `enabled`: boolean, `success` | none defined |
| `setOSDName` | `name`: string | `success` | none defined (no validation) |
| `getOSDName` | none | `name`: string, `success` | none defined |
| `setVendorId` | `vendorid`: hexadecimal string | `success` | general error when `vendorid` is empty |
| `getVendorId` | none | `vendorid`: string, `success` | none defined |
| `getDeviceList` | none | `numberofdevices`: number, `deviceList`: array of {`logicalAddress`: number, `vendorID`: string, `osdName`: string}, `success` | general error if the implementation instance is missing |
| `sendStandbyMessage` | none | `success` | general error when CEC is disabled or the send fails |
| `performOTPAction` | none | `success` | general error when CEC or OTP is disabled, or the send fails |
| `sendKeyPressEvent` | `logicalAddress`: number (0 to 15), `keyCode`: number | `success` | general error for `logicalAddress` above 15; not-supported error for an unsupported `keyCode` |
| `getActiveSourceStatus` | none | `status`: boolean, `success` | none defined |

### JSON-RPC notifications (7)
| Notification | Params | Emitted when |
|---|---|---|
| `onDeviceAdded` | `logicalAddress` | a device becomes present |
| `onDeviceRemoved` | `logicalAddress` | a device becomes absent |
| `onDeviceInfoUpdated` | `logicalAddress` | a device's vendor ID or OSD name changes |
| `onActiveSourceStatusUpdated` | `status` | the active source status is re-evaluated (CEC message, hot-plug disconnect, deactivation) |
| `standbyMessageReceived` | `logicalAddress` | a CEC Standby message is received |
| `onKeyPressEvent` | `logicalAddress`, `keyCode` | UserControlPressed is received |
| `onKeyReleaseEvent` | `logicalAddress` | UserControlReleased is received |

### Example
Request to press the Select key on the TV (logical address 0):
```json
{"jsonrpc":"2.0","id":42,"method":"org.rdk.HdmiCecSource.sendKeyPressEvent","params":{"logicalAddress":0,"keyCode":0}}
```
Expected response:
```json
{"jsonrpc":"2.0","id":42,"result":{"success":true}}
```
Other request examples: `Tests/vDeviceTests/HdmiCECSource_Curl.py`.

### Other interfaces
- CEC bus messages handled: ActiveSource, RequestActiveSource, Standby, GetCECVersion, CECVersion, GiveOSDName, SetOSDName, GivePhysicalAddress, ReportPhysicalAddress, GiveDeviceVendorID, DeviceVendorID, RoutingChange, RoutingInformation, SetStreamPath, GiveDevicePowerStatus, ReportPowerStatus, UserControlPressed, UserControlReleased, FeatureAbort, Abort, Polling.
- Persistent storage: `/opt/persistent/ds/cecData_2.json`.

## Performance
No latency or throughput targets are defined for the plugin. The following timing and resource parameters are fixed in the implementation and are the measurable behavior of record:

| Parameter | Value | Source |
|---|---|---|
| Implementation activation timeout | 5000 ms | `HdmiCecSource::Initialize` |
| PowerManager connection retry | every 200 ms, up to 25 times | `InitializePowerManager` |
| Poll range | logical addresses 0 to 14, own address skipped | `threadRun`, `pingDeviceUpdateList` |
| Device info request wait | 2 s before each OSD name and each vendor ID request | `threadUpdateCheck` |
| Device info retries | up to 5 iterations per device, then the device is left without the missing value | `threadUpdateCheck` |
| Key frame send timeout | 100 ms for each UserControlPressed and UserControlReleased | `sendKeyPressEvent`, `sendKeyReleaseEvent` |
| Deep sleep back-off | 200 ms sleep per loop in polling, update and key threads | `threadRun`, `threadUpdateCheck`, `threadSendKeyEvent` |
| OTP inter-message delay | 10 ms between ImageViewOn and ActiveSource, and between ActiveSource and GiveDevicePowerStatus | `PerformOTPAction` |
| Device cache size | 16 entries | `deviceList[16]` |
| Received frame log buffer | 512 characters, truncated to fit | `HdmiCecSourceFrameListener::notify` |

No automated performance tests or recorded results exist.

## Security

### Trust boundaries and assumptions
- JSON-RPC callers are authenticated and authorized by the Thunder framework; the plugin implements no authentication of its own.
- CEC frames from the HDMI bus are untrusted input; any device on the bus can send them.
- The persisted settings file `/opt/persistent/ds/cecData_2.json` is trusted local storage.

### Threat analysis
| Threat | Current mitigation | Gap |
|---|---|---|
| Malformed JSON-RPC parameters | `sendKeyPressEvent` rejects a logical address above 15 and any key code outside the supported set; `setVendorId` rejects an empty value and falls back to the default on malformed or out-of-range input | `setOSDName` accepts any string, including an empty one, with no length or character checks |
| Unintended remote control via key injection | Only the supported key codes (volume, mute, navigation, select, home, back, digits) can be sent | None identified |
| Malformed or hostile CEC frames | Frames are decoded by the CEC message decoder; the logged frame dump is bounded; Abort from the broadcast address gets no reply; device cache index is a logical address of 0 to 15; send failures are caught | No rate limit on inbound frames |
| Resource exhaustion through API calls | Notification registration ignores duplicates | The key press queue has no size limit; the key sending thread does not catch exceptions from a failed send |
| Use on an unsupported device class | Activation returns "Not supported" on TV or unknown profiles | None identified |
| Tampering with persisted settings | Missing or absent keys fall back to defaults | File permissions and integrity checks are not defined by this plugin |

### Security requirements
- The plugin SHALL validate `sendKeyPressEvent` inputs before queuing a key (see "Key presses can be sent to a CEC device").
- The plugin SHALL NOT provide CEC functionality on a non-STB profile (see "Plugin activation is limited to the STB profile").
- The plugin SHALL fall back to the default vendor ID for malformed input (see "Vendor ID is configurable and persisted").
- The plugin SHALL NOT reply to Abort from the broadcast address (see "Unsupported CEC commands are aborted").
- Exceptions raised while sending CEC frames from the inbound message handlers, `sendStandbyMessage`, and `performOTPAction` SHALL be caught and logged and SHALL NOT terminate the plugin.

### Security validation
- L1: `SendKeyPressEvent_Failure1`, `SendKeyPressEvent_Failure2`, `SetVendorId_Failure1`, `SetVendorId_Exception`, `HdmiCecSourceInitialize_UnsupportedProfile`, `SetOSDName_EmptyString_Success`, and the `*_sendfailure` cases.
- L2: `SendKeyPressEventWithInvalidLogicalAddress`, `SendKeyPressEventWithInvalidKeyCode`.
- vDevice: `TCID28_Invalid_VendorID_Nochange`, `TCID31_Invalid_OTP_Setnochange`, `TCID32_Invalid_OSD_Setnochange`.
- No dedicated penetration or fuzz testing exists.

## Versioning & Compatibility
- Version scheme: the plugin and implementation register with `SERVICE_REGISTRATION` using `API_VERSION_NUMBER_MAJOR.MINOR.PATCH`, currently 1.0.8 (major.minor.patch).
- Change tracking: each version change requires an entry in `plugin/CHANGELOG.md` using the labels Added, Changed, Deprecated, Removed, Fixed, Security. The workflow `.github/workflows/update-changelog-and-api-version.yml` fails a pull request that does not modify a `CHANGELOG.md`.
- CEC protocol compatibility: the plugin reports CEC version 1.4 in response to GetCECVersion.
- Settings compatibility: the persisted file has the keys `cecEnabled`, `cecOTPEnabled`, `cecOSDName`, `cecVendorId`. A missing file or key is replaced by its default and written back, so settings files from earlier releases that lack a key continue to load.
- Platform compatibility: activation is limited to the STB profile; the interface is `Exchange::IHdmiCecSource` from the Thunder interfaces repository.
- Migration: no migration steps beyond default write-back are implemented.

## Conformance Testing & Validation

### Test suites
- L1 unit tests: `Tests/L1Tests/tests/test_HdmiCecSource.cpp` (92 `TEST_F` entries).
- L2 tests (COM-RPC, JSON-RPC and injected CEC frames): `Tests/L2Tests/tests/HdmiCecSource_L2Test.cpp` (58 `TEST_F` entries).
- Virtual-device tests: `Tests/vDeviceTests/Testcases/TCID01` to `TCID33` (Python, run through `SuitManager.py`).

### Requirement to test traceability
| Requirement area | L1 | L2 | vDevice |
|---|---|---|---|
| Activation and profile gating | `HdmiCecSourceInitialize_UnsupportedProfile`, `GetInformation` | none | none |
| Enabled state and persistence | `getEnabledTrue`, `loadSettings_*` | `SetEnabled_*`, `GetEnabled_*` | `TCID03`, `TCID08`, `TCID09`, `TCID23`, `TCID29`, `TCID30` |
| OTP setting and OTP action | `SetOTPEnabled_*`, `GetOTPEnabled_*`, `PerformOTPAction_*` | `SetOTPEnabled_*`, `GetOTPEnabled_*`, `PerformOTPAction_*` | `TCID04`, `TCID06`, `TCID11`, `TCID12`, `TCID16`, `TCID26`, `TCID27`, `TCID31` |
| OSD name | `setOSDName`, `SetOSDName_EmptyString_Success` | `SetOSDName_*`, `GetOSDName_*` | `TCID10`, `TCID15`, `TCID32` |
| Vendor ID | `setVendorId`, `SetVendorId_*`, `GetVendorId_Success` | `SetVendorId_*`, `GetVendorId_*` | `TCID05`, `TCID13`, `TCID14`, `TCID28` |
| Device list and discovery | `getDeviceList`, `pingDeviceUpdateList_*`, `addDevice_unspecifiedDevice`, `removeDevice_unspecifiedDevice` | `GetDeviceList_*`, `OnDeviceAddedEvent` | `TCID02`, `TCID21`, `TCID22`, `TCID25` |
| Standby message | `sendStandbyMessage*` | `SendStandbyMessage_*` | `TCID01`, `TCID19`, `TCID20`, `TCID24` |
| Key press | `sendKeyPressEvent*`, `SendKeyPressEvent_Failure*` | `SendKeyPressEvent_*`, `SendKeyPressEventWith*` | `TCID07` |
| Active source tracking | `getActiveSourceStatus*`, `activeSourceProcess`, `routing*Process`, `setStreamPathProcess` | `GetActiveSourceStatus_*`, `Inject*Routing*`, `InjectSetStreamPath*`, `InjectActiveSource*` | `TCID18`, `TCID27` |
| Inbound CEC messages | `*Process`, `*_sendfailure`, `FeatureAbortMessage`, `pollingProcess_success` | `Inject*FrameAndVerify*` | `TCID17` |
| Standby and key notifications | `standyProcess`, `userControlPressedProcess`, `userControlReleasedrocess` | `InjectStandbyFrameAndVerifyEvent`, `InjectUserControl*FrameAndVerifyEvent` | none |
| HDMI hot-plug and LG vendor ID | `hdmiEventHandler_*`, `SetLgTV`, `giveDeviceVendorIdProcess_LGTV` | none | none |
| Power state changes | `powerModeChanged*` | none | none |

Requirements with no test in a given suite are marked `none`. Deactivation behavior (`onActiveSourceStatusUpdated` false, remote connection loss) and the notification observer register/unregister requirement have no dedicated test.

### How to run
- L1 and L2: see `Tests/README.md` (GitHub workflow `tests-trigger.yml` with `act`, or the `L1-tests.yml` and `L2-tests.yml` workflows).
- vDevice: see `Tests/vDeviceTests/README.txt.txt` (`python3 suiteManager.py hdmicecsource`; endpoint overrides `TARGET_HOST`, `JSONRPC_PORT`, `VCOMPONENT_PORT`).

### Results tracking
- `.github/workflows/L1-tests.yml` and `.github/workflows/L2-tests.yml` build with and without coverage and generate a coverage report titled "entservices-hdmicecsource coverage" for the with-coverage run.
- vDevice test results are not stored in this spec; no result tracking is defined for them.

## Covered Code
- plugin/HdmiCecSource.cpp:
    - HdmiCecSource::Initialize
    - HdmiCecSource::Deinitialize
    - HdmiCecSource::Information
    - HdmiCecSource::Deactivated
- plugin/HdmiCecSource.h:
    - HdmiCecSource::Notification::Deactivated
    - HdmiCecSource::Notification::OnDeviceAdded
    - HdmiCecSource::Notification::OnDeviceRemoved
    - HdmiCecSource::Notification::OnDeviceInfoUpdated
    - HdmiCecSource::Notification::OnActiveSourceStatusUpdated
    - HdmiCecSource::Notification::StandbyMessageReceived
    - HdmiCecSource::Notification::OnKeyPressEvent
    - HdmiCecSource::Notification::OnKeyReleaseEvent
- plugin/HdmiCecSourceImplementation.cpp:
    - HdmiCecSourceFrameListener::notify
    - HdmiCecSourceProcessor::process (ActiveSource, RequestActiveSource, Standby, GetCECVersion, CECVersion, GiveOSDName, GivePhysicalAddress, GiveDeviceVendorID, SetOSDName, RoutingChange, RoutingInformation, SetStreamPath, ReportPhysicalAddress, DeviceVendorID, GiveDevicePowerStatus, ReportPowerStatus, UserControlPressed, UserControlReleased, FeatureAbort, Abort, Polling)
    - HdmiCecSourceImplementation::HdmiCecSourceImplementation
    - HdmiCecSourceImplementation::~HdmiCecSourceImplementation
    - HdmiCecSourceImplementation::Configure
    - HdmiCecSourceImplementation::OnDeviceSettingsActivated
    - HdmiCecSourceImplementation::OnDeviceSettingsDeactivated
    - HdmiCecSourceImplementation::registerEventHandlers
    - HdmiCecSourceImplementation::Register
    - HdmiCecSourceImplementation::Unregister
    - HdmiCecSourceImplementation::addDevice
    - HdmiCecSourceImplementation::removeDevice
    - HdmiCecSourceImplementation::GetActiveSourceStatus
    - HdmiCecSourceImplementation::getUIKeyCode
    - HdmiCecSourceImplementation::SendKeyPressEvent
    - HdmiCecSourceImplementation::sendKeyPressEvent
    - HdmiCecSourceImplementation::sendKeyReleaseEvent
    - HdmiCecSourceImplementation::SendStandbyMessage
    - HdmiCecSourceImplementation::InitializePowerManager
    - HdmiCecSourceImplementation::onPowerModeChanged
    - HdmiCecSourceImplementation::resumeCecStack
    - HdmiCecSourceImplementation::dispatchEvent
    - HdmiCecSourceImplementation::Dispatch
    - HdmiCecSourceImplementation::onHdmiHotPlug
    - HdmiCecSourceImplementation::loadSettings
    - HdmiCecSourceImplementation::SetEnabled
    - HdmiCecSourceImplementation::setEnabledInternal
    - HdmiCecSourceImplementation::SetOTPEnabled
    - HdmiCecSourceImplementation::CECEnable
    - HdmiCecSourceImplementation::CECDisable
    - HdmiCecSourceImplementation::getPhysicalAddress
    - HdmiCecSourceImplementation::getLogicalAddress
    - HdmiCecSourceImplementation::GetEnabled
    - HdmiCecSourceImplementation::GetOTPEnabled
    - HdmiCecSourceImplementation::GetOSDName
    - HdmiCecSourceImplementation::SetOSDName
    - HdmiCecSourceImplementation::GetVendorId
    - HdmiCecSourceImplementation::SetVendorId
    - HdmiCecSourceImplementation::PerformOTPAction
    - HdmiCecSourceImplementation::GetDeviceList
    - HdmiCecSourceImplementation::pingDeviceUpdateList
    - HdmiCecSourceImplementation::removeAllCecDevices
    - HdmiCecSourceImplementation::sendUnencryptMsg
    - HdmiCecSourceImplementation::requestVendorID
    - HdmiCecSourceImplementation::requestOsdName
    - HdmiCecSourceImplementation::requestCecDevDetails
    - HdmiCecSourceImplementation::threadRun
    - HdmiCecSourceImplementation::threadSendKeyEvent
    - HdmiCecSourceImplementation::threadUpdateCheck
    - HdmiCecSourceImplementation::sendDeviceUpdateInfo
    - HdmiCecSourceImplementation::sendActiveSourceEvent
    - HdmiCecSourceImplementation::SendStandbyMsgEvent
    - HdmiCecSourceImplementation::SendKeyReleaseMsgEvent
    - HdmiCecSourceImplementation::SendKeyPressMsgEvent
- plugin/HdmiCecSourceImplementation.h:
    - CECDeviceInfo_2::update
    - CECDeviceInfo_2::clear
    - HdmiCecSourceImplementation::HotPlugJob::Dispatch
    - HdmiCecSourceImplementation::DSVideoPortNotification::OnResolutionPostChange
    - HdmiCecSourceImplementation::DSDisplayHotPlugNotification::OnDisplayHDMIHotPlug
    - HdmiCecSourceImplementation::PowerManagerNotification::OnPowerModeChanged
- plugin/HdmiCecSource.conf.in:
    - callsign and autostart configuration
- plugin/HdmiCecSource.config:
    - callsign and autostart configuration

---

## Open Queries
- `isLGTvConnected` is set when an LG display is detected but is not cleared when a non-LG display is connected later; confirm whether the LG vendor ID should persist until deactivation.
- Behavior when EDID cannot be read during HDMI connect is not specified: the LG flag is left unchanged and the vendor ID broadcast still occurs.
- `setOSDName` accepts any string, including an empty one, with no length limit; confirm whether the CEC OSD name length limit should be enforced.
- The key press queue has no size limit and `threadSendKeyEvent` does not catch exceptions from a failed send; confirm whether bounds and exception handling are required.
- File permissions and integrity protection for `/opt/persistent/ds/cecData_2.json` are not defined.
- No performance targets (latency or throughput) are defined; the timing table records implemented values only.
- No tests cover plugin deactivation, remote connection loss, or observer register/unregister; confirm whether tests are required.
- Test results for the vDevice suite are not tracked; confirm where results should be recorded.

## References
- `openspec/changes/add-hdmicecsource-spec/proposal.md`
- `plugin/README.md`
- `plugin/CHANGELOG.md`
- `ARCHITECTURE.md`
- `Tests/README.md`
- `Tests/vDeviceTests/README.txt.txt`
- `.github/workflows/L1-tests.yml`, `.github/workflows/L2-tests.yml`, `.github/workflows/update-changelog-and-api-version.yml`

## Change History
- [2026-12-22] - openspec-templater - Restructured to match spec template.
- [2026-12-22] - openspec-coverage follow-up - Completed Covered Code, added architecture diagram and mapping, interface tables, performance, security, versioning, test traceability, and a requirement for implementation process loss.
