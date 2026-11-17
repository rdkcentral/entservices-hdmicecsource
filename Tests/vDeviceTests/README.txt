To execute the cases inside qemu

cd /tmp

git clone git@github.com:rdkcentral/entservices-hdmicecsource.git

cd entservices-hdmicecsource/Tests/vDeviceTests

Install the Python dependency for event notification tests:
python3 -m pip install -r requirements.txt

Manual JSON-RPC request reference:
- Curl_Commands.md contains the API curl requests used by
  run_hdmicecsource_curls.sh, including event registration and the example
  OSD-name and Vendor ID round-trips.

EXECUTION:
Help:
python3 SuiteManager.py -h
python3 SuiteManager.py --help
python3 SuiteManager.py hdmicecsource --help

Help shows syntax, options, examples, environment settings, and every registered
testcase ID with its full module name, generated from SUITES.
There are no interactive prompts. Help does not run tests, initialize devices,
or contact services. Select a testcase with its ID (for example TCID09) or its
full module name. Use --tests with multiple IDs/names, or repeat --test; selected
cases run in the supplied order. Without a selector, all cases run.

with time : python3 SuiteManager.py -t hdmicecsource
without time: python3 SuiteManager.py hdmicecsource
single test: python3 SuiteManager.py hdmicecsource --test TCID09
multiple tests: python3 SuiteManager.py hdmicecsource --tests TCID09 TCID12
full module name: python3 SuiteManager.py hdmicecsource --test TCID01_Send_Standby_Message
multiple --test options are also supported for backward compatibility

RDK profile setup:
SuiteManager invokes the bundled RDKProfile.sh once before the suite to set
RDK_PROFILE=STB on the target, then restores the original target
/etc/device.properties after the suite, including when a test fails. Windows
host runs manage the target over SSH; POSIX runs use SSH for non-loopback
TARGET_HOST values or when an RDK_PROFILE_SSH_* variable is set, and otherwise
manage the local target. Local profile management requires root; the target
SSH user defaults to root and must be able to update /etc/device.properties.
Configure:
- RDK_PROFILE_SSH_HOST (default: TARGET_HOST)
- RDK_PROFILE_SSH_PORT (default: 1124; QEMU SSH port forwarding)
- RDK_PROFILE_SSH_USER (default: root)
- RDK_PROFILE_SSH_KEY (optional private key)

OpenSSH must allow non-interactive authentication. The script does not restart
services; profile consumers that only read device.properties during startup
may require a separate restart.

Device-list scenarios:
- TCID05_Get_Devicelist verifies sequential device additions/removals across
  logical addresses 3, 4, 8, and 11, including OSD-name readback.
- TCID06_Get_Devicelist_CEC_Disabled checks that the list is empty while CEC is disabled.
- TCID07_Get_Devicelist_Invalid_Port checks that an out-of-range port does not change the list.

Default Actions:
Plugin lifecycle is per-test. Before every selected test, the plugin is
activated and Init_Devicelist_Populate is run. The plugin is deactivated after
that test, including setup or test failures:
- hdmicecsource -> Controller.1.activate(callsign=org.rdk.HdmiCecSource)
- Init_Devicelist_Populate -> test -> Controller.1.deactivate

Disable default activation only if needed:
- export AUTO_ACTIVATE_PLUGINS=0

Plugin activation is retried for up to 40 seconds. The post-activation wait
defaults to 6 seconds and can be changed with:
- export HDMICEC_PLUGIN_INIT_WAIT=<seconds>
- export PLUGIN_INIT_WAIT=<seconds> (shared fallback)


If the testcases fail with "connection refused", configure endpoint host/ports before running.

Defaults used by the tests:
- MW JSON-RPC: http://127.0.0.1:9998/jsonrpc
- vComponent API: http://127.0.0.1:8080/api/postKVP

Useful overrides:
- TARGET_HOST (applies to both endpoints)
- JSONRPC_PORT
- VCOMPONENT_PORT
- WPEFRAMEWORK_JSONRPC_URL (full URL, highest priority)
- VCOMPONENT_API_URL (full URL, highest priority)

Examples:

# when running directly inside QEMU guest (services on localhost)
python3 SuiteManager.py hdmicecsource

# when running from host against QEMU target IP
export TARGET_HOST=192.168.1.50
export RDK_PROFILE_SSH_PORT=22
export JSONRPC_PORT=9998
export VCOMPONENT_PORT=8080
python3 SuiteManager.py hdmicecsource

# when running from a POSIX host through QEMU loopback port forwarding
export RDK_PROFILE_SSH_HOST=127.0.0.1
export RDK_PROFILE_SSH_PORT=1124
python3 SuiteManager.py hdmicecsource

# full URL override form
export WPEFRAMEWORK_JSONRPC_URL=http://192.168.1.50:9998/jsonrpc
export VCOMPONENT_API_URL=http://192.168.1.50:8080/api/postKVP
python3 SuiteManager.py hdmicecsource

TCID01_Send_Standby_Message and
TCID02_Send_Standby_Message_CEC_Disabled inspect the target WPEFramework
systemd journal. They can run inside the guest or from a Windows/remote host;
the suite reads the journal over SSH when remote target management is selected.

Troubleshooting:
- If you see connection errors, verify WPEFramework JSON-RPC and the vComponent API are reachable using the endpoint overrides above.
- Event testcases use a persistent WebSocket connection through JsonRpcEventClient
  (websocket_events.py), backed by websocket-client when installed or the
  built-in stdlib_websocket.py client otherwise. Set
  WPEFRAMEWORK_WEBSOCKET_URL if the WebSocket endpoint differs from the JSON-RPC
  URL derived from WPEFRAMEWORK_JSONRPC_URL.
