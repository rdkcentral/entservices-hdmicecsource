# Spec Delta

## Purpose

Defines the behavior of the `org.rdk.HdmiCecSource` Thunder plugin, which lets an RDK set-top box act as an HDMI CEC source: discovering CEC devices, exchanging CEC messages, and exposing control and events over JSON-RPC.

## ADDED Requirements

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
The plugin SHALL persist enabled, OTP enabled, OSD name, and vendor ID in `/opt/persistent/ds/cecData_2.json`. When the file or a key is missing, the plugin SHALL use the defaults (enabled true, OTP enabled true, OSD name "TV Box", vendor ID 0x0019FB) and SHALL write them to the file.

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
