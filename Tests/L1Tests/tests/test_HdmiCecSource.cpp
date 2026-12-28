/*
 * If not stated otherwise in this file or this component's LICENSE file the
 * following copyright and licenses apply:
 *
 * Copyright 2022 RDK Management
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 * http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

#include <gtest/gtest.h>
#include <gmock/gmock.h>
#include <algorithm>
#include <cerrno>
#include <cstdlib>
#include <iostream>
#include <fstream>
#include <functional>
#include <string>
#include <unistd.h>

#include "HdmiCecSourceImplementation.h"
#include "HdmiCec.h"
#include "HdmiCecSource.h"
#include "PowerManagerMock.h"
#include "FactoriesImplementation.h"
#include "IarmBusMock.h"
#include "ServiceMock.h"
#include "DeviceSettingsMock.h"
#include "DeviceSettingsDisplayMock.h"
#include "DeviceSettingsVideoPortMock.h"
#include "HdmiCecMock.h"
#include "ThunderPortability.h"
#include "COMLinkMock.h"
#include "HdmiCecSourceMock.h"
#include "WorkerPoolImplementation.h"
#include "WrapsMock.h"
#include "TelemetryMock.h"

#define JSON_TIMEOUT   (1000)
#define CEC_SETTING_ENABLED_FILE "/opt/persistent/ds/cecData_2.json"
#define CEC_SETTING_OTP_ENABLED "cecOTPEnabled"
#define CEC_SETTING_ENABLED "cecEnabled"
#define CEC_SETTING_OSD_NAME "cecOSDName"
#define CEC_SETTING_VENDOR_ID "cecVendorId"

using namespace WPEFramework;
using ::testing::NiceMock;

namespace
{
    static std::string shellQuote(const char* value)
    {
        std::string quoted("'");
        for (const char* current = value; *current != '\0'; ++current) {
            if (*current == '\'') {
                quoted += "'\\''";
            } else {
                quoted += *current;
            }
        }
        return quoted + "'";
    }

    static bool runSudo(const std::string& command)
    {
        return std::system(("sudo -n " + command).c_str()) == 0;
    }

	static void removeFile(const char* fileName)
	{
        if (std::remove(fileName) == 0 || errno == ENOENT) {
            return;
        }
        if (!runSudo("rm -f " + shellQuote(fileName))) {
            printf("File %s failed to remove\n", fileName);
            perror("Error deleting file");
        }
	}

    static bool tryPlainWrite(const char* fileName, const char* fileContent)
    {
        std::ofstream fileContentStream(fileName);
        if (!fileContentStream.is_open()) {
            return false;
        }
        fileContentStream << fileContent << "\n";
        fileContentStream.close();
        return !fileContentStream.fail();
    }

	static void createFile(const char* fileName, const char* fileContent)
	{
        if (tryPlainWrite(fileName, fileContent)) {
            return;
        }

        char temporaryName[] = "/tmp/hdmi-cec-source-XXXXXX";
        const int descriptor = mkstemp(temporaryName);
        if (descriptor < 0) {
            printf("File %s failed to create\n", fileName);
            return;
        }
        const std::string content = std::string(fileContent) + "\n";
        const ssize_t written = write(descriptor, content.data(), content.size());
        close(descriptor);

        const std::string path(fileName);
        const std::string directory = path.substr(0, path.find_last_of('/'));
        const bool copied = written == static_cast<ssize_t>(content.size()) &&
            runSudo("mkdir -p " + shellQuote(directory.c_str())) &&
            runSudo("cp " + shellQuote(temporaryName) + " " + shellQuote(fileName)) &&
            runSudo("chmod 666 " + shellQuote(fileName));
        std::remove(temporaryName);
        if (!copied) {
            printf("File %s failed to create\n", fileName);
        }
	}

	static void CreateCecSettingsFile(const std::string& filePath, bool cecEnabled = true, bool cecOTPEnabled = true, const std::string& osdName = "TV Box", unsigned int vendorId = 0x0019FB)
	{
		Core::File file(filePath);
		
		if (file.Exists()) {
			file.Destroy();
		}
		
		file.Create();
		
		JsonObject parameters;
		parameters[CEC_SETTING_ENABLED] = cecEnabled;
		parameters[CEC_SETTING_OTP_ENABLED] = cecOTPEnabled;
		parameters[CEC_SETTING_OSD_NAME] = osdName;
		parameters[CEC_SETTING_VENDOR_ID] = vendorId;
		
		parameters.IElement::ToFile(file);
		file.Close();
	}

	static void CreateCecSettingsFileNoParams(const std::string& filePath)
	{
		Core::File file(filePath);
		
		if (file.Exists()) {
			file.Destroy();
		}
		
		file.Create();
		file.Close();
	}

    // Helper function to create EDID bytes for LG TV
    // LG TV is identified by manufacturer bytes: edidVec.at(8) == 0x1E and edidVec.at(9) == 0x6D
	static std::vector<uint8_t> createLGTVEdidBytes()
	{
		std::vector<uint8_t> edidVec(128, 0x00); // Standard EDID is 128 bytes
		// Set LG manufacturer ID at bytes 8 and 9
		edidVec[8] = 0x1E;
		edidVec[9] = 0x6D;
		return edidVec;
	}
}

typedef enum : uint32_t {
    HdmiCecSource_OnDeviceAdded = 0x00000001,
    HdmiCecSource_OnDeviceRemoved = 0x00000002,
    HdmiCecSource_OnDeviceInfoUpdated = 0x00000004,
    HdmiCecSource_OnActiveSourceStatusUpdated = 0x00000008,
    HdmiCecSource_StandbyMessageReceived = 0x00000010,
    HdmiCecSource_OnKeyReleaseEvent = 0x00000020,
    HdmiCecSource_OnKeyPressEvent = 0x00000040,
} HdmiCecSourceEventType_t;


class NotificationHandler : public Exchange::IHdmiCecSource::INotification {
    private:
        /** @brief Mutex */
        std::mutex m_mutex;

        /** @brief Condition variable */
        std::condition_variable m_condition_variable;

        /** @brief Event signalled flag */
        uint32_t m_event_signalled;
        bool m_OnDeviceAdded_signalled =false;
        bool m_onDeviceRemoved_signalled =false;
        bool m_OnDeviceInfoUpdated_signalled =false;
        bool m_OnActiveSourceStatusUpdated_signalled = false;
        bool m_StandbyMessageReceived_signalled = false;
        bool m_OnKeyReleaseEvent=false;
        bool m_OnKeyPressEvent=false;


        BEGIN_INTERFACE_MAP(Notification)
        INTERFACE_ENTRY(Exchange::IHdmiCecSource::INotification)
        END_INTERFACE_MAP

    public:
        NotificationHandler(){}
        ~NotificationHandler(){}

        void OnDeviceAdded(const int logicalAddress) override
        {
            TEST_LOG("OnDeviceAdded event trigger ***\n");
            std::unique_lock<std::mutex> lock(m_mutex);

            TEST_LOG("LogicalAddress: %d\n", logicalAddress);
            m_event_signalled |= HdmiCecSource_OnDeviceAdded;
            m_OnDeviceAdded_signalled = true;
            m_condition_variable.notify_one();
            

        }
        void OnDeviceRemoved(const int logicalAddress) override
        {
            TEST_LOG("OnDeviceRemoved event trigger ***\n");
            std::unique_lock<std::mutex> lock(m_mutex);

            TEST_LOG("LogicalAddress: %d\n", logicalAddress);
            m_event_signalled |= HdmiCecSource_OnDeviceRemoved;
            m_onDeviceRemoved_signalled = true;
            m_condition_variable.notify_one();
        }
        void OnDeviceInfoUpdated(const int logicalAddress) override
        {
            TEST_LOG("OnDeviceInfoUpdated event trigger ***\n");
            std::unique_lock<std::mutex> lock(m_mutex);

            TEST_LOG("LogicalAddress: %d\n", logicalAddress);
            m_event_signalled |= HdmiCecSource_OnDeviceInfoUpdated;
            m_OnDeviceInfoUpdated_signalled = true;
            m_condition_variable.notify_one();
        }
        void OnActiveSourceStatusUpdated(const bool status) override
        {
            TEST_LOG("OnActiveSourceStatusUpdated event trigger ***\n");
            std::unique_lock<std::mutex> lock(m_mutex);

            TEST_LOG("status: %d\n", status);
            m_event_signalled |= HdmiCecSource_OnActiveSourceStatusUpdated;
            m_OnActiveSourceStatusUpdated_signalled = true;
            m_condition_variable.notify_one();
        }
        void StandbyMessageReceived(const int logicalAddress) override
        {
            TEST_LOG("StandbyMessageReceived event trigger ***\n");
            std::unique_lock<std::mutex> lock(m_mutex);

            TEST_LOG("LogicalAddress: %d\n", logicalAddress);
            m_event_signalled |= HdmiCecSource_StandbyMessageReceived;
            m_StandbyMessageReceived_signalled = true;
            m_condition_variable.notify_one();
        }
        void OnKeyReleaseEvent(const int logicalAddress) override
        {
            TEST_LOG("OnKeyReleaseEvent event trigger ***\n");
            std::unique_lock<std::mutex> lock(m_mutex);

            TEST_LOG("LogicalAddress: %d\n", logicalAddress);
            m_event_signalled |= HdmiCecSource_OnKeyReleaseEvent;
            m_OnKeyReleaseEvent = true;
            m_condition_variable.notify_one();
        }
        void OnKeyPressEvent(const int logicalAddress, const int keyCode) override
        {
            TEST_LOG("OnKeyPressEvent event trigger ***\n");
            std::unique_lock<std::mutex> lock(m_mutex);

            TEST_LOG("LogicalAddress: %d\n", logicalAddress);
            TEST_LOG("KeyCode: %d\n", keyCode);
            m_event_signalled |= HdmiCecSource_OnKeyPressEvent;
            m_OnKeyPressEvent = true;
            m_condition_variable.notify_one();
        }

        bool WaitForRequestStatus(uint32_t timeout_ms, HdmiCecSourceEventType_t expected_status)
        {
            std::unique_lock<std::mutex> lock(m_mutex);
            auto now = std::chrono::system_clock::now();
            std::chrono::milliseconds timeout(timeout_ms);
            bool signalled = false;

            while (!(expected_status & m_event_signalled))
            {
              if (m_condition_variable.wait_until(lock, now + timeout) == std::cv_status::timeout)
              {
                 TEST_LOG("Timeout waiting for request status event");
                 break;
              }
            }

            switch(m_event_signalled)
            {
                case HdmiCecSource_OnDeviceAdded:
                    signalled = m_OnDeviceAdded_signalled;
                    break;
                case HdmiCecSource_OnDeviceRemoved:
                    signalled = m_onDeviceRemoved_signalled;
                    break;
                case HdmiCecSource_OnDeviceInfoUpdated:
                    signalled = m_OnDeviceInfoUpdated_signalled;
                    break;
                case HdmiCecSource_OnActiveSourceStatusUpdated:
                    signalled = m_OnActiveSourceStatusUpdated_signalled;
                    break;
                case HdmiCecSource_StandbyMessageReceived:
                    signalled = m_StandbyMessageReceived_signalled;
                    break;
                case HdmiCecSource_OnKeyReleaseEvent:
                    signalled = m_OnKeyReleaseEvent;
                    break;
                case HdmiCecSource_OnKeyPressEvent:
                    signalled = m_OnKeyPressEvent;
                    break;
                default:
                    signalled = false;
                    break;
            }
                

            signalled = m_event_signalled;
            return signalled;
        }
    };

class ReferenceCountedNotification : public Exchange::IHdmiCecSource::INotification {
public:
    uint32_t AddRef() const override
    {
        return ++_references;
    }

    uint32_t Release() const override
    {
        return --_references;
    }

    BEGIN_INTERFACE_MAP(ReferenceCountedNotification)
        INTERFACE_ENTRY(Exchange::IHdmiCecSource::INotification)
    END_INTERFACE_MAP

    void StandbyMessageReceived(const int) override
    {
        if (_callback) {
            _callback();
        }
    }

    void SetCallback(std::function<void()> callback)
    {
        _callback = std::move(callback);
    }

    uint32_t References() const
    {
        return _references.load();
    }

private:
    mutable std::atomic<uint32_t> _references{0};
    std::function<void()> _callback;
};

class HdmiCecSourceTest : public ::testing::Test {
protected:
    Core::ProxyType<Plugin::HdmiCecSource> plugin;
    Core::JSONRPC::Handler& handler;
    DECL_CORE_JSONRPC_CONX connection;
    string response;
    IarmBusImplMock   *p_iarmBusImplMock = nullptr ;
    IARM_EventHandler_t cecMgrEventHandler;
    IARM_EventHandler_t pwrMgrEventHandler;
    LibCCECImplMock      *p_libCCECImplMock = nullptr ;
    ConnectionImplMock      *p_connectionImplMock = nullptr ;
    MessageEncoderMock      *p_messageEncoderMock = nullptr ;
    WrapsImplMock *p_wrapsImplMock = nullptr;
    ServiceMock  *p_serviceMock  = nullptr;
    HdmiCecSourceMock       *p_hdmiCecSourceMock = nullptr;
    TelemetryApiImplMock *p_telemetryApiImplMock = nullptr;
    testing::NiceMock<COMLinkMock> comLinkMock;
    testing::NiceMock<ServiceMock> service;
    Core::ProxyType<WorkerPoolImplementation> workerPool;
    Core::ProxyType<Plugin::HdmiCecSourceImplementation> HdmiCecSourceImplementationImpl;
    Exchange::IHdmiCecSource::INotification *HdmiCecSourceNotification = nullptr;
    Exchange::IDeviceSettingsDisplay::IDisplayHDMIHotPlugNotification *dsDisplayNotification = nullptr;

    HdmiCecSourceTest()
        : plugin(Core::ProxyType<Plugin::HdmiCecSource>::Create())
        , handler(*(plugin))
        , INIT_CONX(1, 0)
        , workerPool(Core::ProxyType<WorkerPoolImplementation>::Create(
            2, Core::Thread::DefaultStackSize(), 16))
    {
        p_iarmBusImplMock  = new testing::NiceMock <IarmBusImplMock>;
        IarmBus::setImpl(p_iarmBusImplMock);

        ON_CALL(DeviceSettingsMock::Mock(), GetDeviceSettingConfigs(::testing::_))
            .WillByDefault(::testing::Invoke(
                [](Exchange::IDeviceSettings::DeviceSettingConfigs& configs) {
                    Exchange::IDeviceSettings::VideoPortTypeConfig typeConfig{};
                    typeConfig.typeId = Exchange::IDeviceSettingsVideoPort::DS_VIDEO_PORT_TYPE_HDMI;
                    typeConfig.name = "HDMI";
                    configs.videoPortTypes.push_back(typeConfig);

                    Exchange::IDeviceSettings::VideoPortPortConfig portConfig{};
                    portConfig.videoPortType = Exchange::IDeviceSettingsVideoPort::DS_VIDEO_PORT_TYPE_HDMI;
                    portConfig.videoPortIndex = 0;
                    configs.videoPorts.push_back(portConfig);
                    return Core::ERROR_NONE;
                }));

        ON_CALL(DeviceSettingsVideoPortMock::Mock(), Register(::testing::_, ::testing::_))
            .WillByDefault(::testing::Return(Core::ERROR_NONE));
        ON_CALL(DeviceSettingsVideoPortMock::Mock(), GetVideoPort(::testing::_, ::testing::_, ::testing::_))
            .WillByDefault(::testing::DoAll(::testing::SetArgReferee<2>(0), ::testing::Return(Core::ERROR_NONE)));
        ON_CALL(DeviceSettingsVideoPortMock::Mock(), IsVideoPortDisplayConnected(::testing::_, ::testing::_))
            .WillByDefault(::testing::DoAll(::testing::SetArgReferee<1>(true), ::testing::Return(Core::ERROR_NONE)));

        ON_CALL(DeviceSettingsDisplayMock::Mock(), Register(::testing::_, ::testing::A<Exchange::IDeviceSettingsDisplay::IDisplayHDMIHotPlugNotification*>()))
            .WillByDefault(::testing::Invoke(
                [&](const string&, Exchange::IDeviceSettingsDisplay::IDisplayHDMIHotPlugNotification* notification) {
                    dsDisplayNotification = notification;
                    return Core::ERROR_NONE;
                }));
        ON_CALL(DeviceSettingsDisplayMock::Mock(), Register(::testing::_, ::testing::A<Exchange::IDeviceSettingsDisplay::INotification*>()))
            .WillByDefault(::testing::Return(Core::ERROR_NONE));
        ON_CALL(DeviceSettingsDisplayMock::Mock(), GetDisplay(::testing::_, ::testing::_, ::testing::_))
            .WillByDefault(::testing::DoAll(::testing::SetArgReferee<2>(0), ::testing::Return(Core::ERROR_NONE)));
        ON_CALL(DeviceSettingsDisplayMock::Mock(), GetDisplayEdidBytes(::testing::_, ::testing::_, ::testing::_))
            .WillByDefault(::testing::Invoke(
                [](const int32_t, uint8_t edid[], const uint16_t edidLength) {
                    if (edid != nullptr) {
                        std::fill(edid, edid + edidLength, 0);
                        if (edidLength > 9) {
                            edid[8] = 0x1E;
                            edid[9] = 0x6D;
                        }
                    }
                    return Core::ERROR_NONE;
                }));

        p_libCCECImplMock  = new testing::NiceMock <LibCCECImplMock>;
        LibCCEC::setImpl(p_libCCECImplMock);

        p_connectionImplMock  = new testing::NiceMock <ConnectionImplMock>;
        Connection::setImpl(p_connectionImplMock);

        p_messageEncoderMock  = new testing::NiceMock <MessageEncoderMock>;
        MessageEncoder::setImpl(p_messageEncoderMock);

        p_serviceMock = new testing::NiceMock <ServiceMock>;

        p_hdmiCecSourceMock = new NiceMock <HdmiCecSourceMock>;

        p_wrapsImplMock = new NiceMock <WrapsImplMock>;

        Wraps::setImpl(p_wrapsImplMock);

        p_telemetryApiImplMock = new NiceMock<TelemetryApiImplMock>;
        TelemetryApi::setImpl(p_telemetryApiImplMock);

        ON_CALL(*p_hdmiCecSourceMock, Register(::testing::_))
        .WillByDefault(::testing::Invoke(
            [&](Exchange::IHdmiCecSource::INotification *notification){
                HdmiCecSourceNotification = notification;
                return Core::ERROR_NONE;;
            }));


        ON_CALL(service, COMLink())
            .WillByDefault(::testing::Invoke(
                  [this]() {
                        TEST_LOG("Pass created comLinkMock: %p ", &comLinkMock);
                        return &comLinkMock;
                    }));

        ON_CALL(service, Register(::testing::_))
            .WillByDefault(::testing::Invoke(
                [&](PluginHost::IPlugin::INotification* notification) {
                    notification->Activated("org.rdk.DeviceSettings", &service);
                }));

        ON_CALL(service, QueryInterface(::testing::_))
            .WillByDefault(::testing::Invoke(
                [&](const uint32_t id) -> void* {
                    if (id == static_cast<uint32_t>(Exchange::IDeviceSettings::ID)) {
                        auto* root = DeviceSettingsMock::Get();
                        root->AddRef();
                        return static_cast<void*>(static_cast<Exchange::IDeviceSettings*>(root));
                    }
                    return nullptr;
                }));

        ON_CALL(service, QueryInterfaceByCallsign(::testing::_, ::testing::_))
            .WillByDefault(::testing::Invoke(
                [&](const uint32_t, const string&) -> void* {
                    auto* root = DeviceSettingsMock::Get();
                    root->AddRef();
                    return static_cast<Exchange::IDeviceSettings*>(root);
                }));

        ON_CALL(comLinkMock, Instantiate(::testing::_, ::testing::_, ::testing::_))
            .WillByDefault(::testing::Invoke(
                [&](const RPC::Object&, const uint32_t, uint32_t&) -> void* {
                    HdmiCecSourceImplementationImpl =
                        Core::ProxyType<Plugin::HdmiCecSourceImplementation>::Create();
                    return &HdmiCecSourceImplementationImpl;
                }));

        //OnCall required for intialize to run properly
        ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const DataBlock&>(::testing::_)))
            .WillByDefault(::testing::ReturnRef(CECFrame::getInstance()));

        //Set enabled needs to be
        ON_CALL(*p_libCCECImplMock, getLogicalAddress(::testing::_))
            .WillByDefault(::testing::Return(0));

        ON_CALL(*p_connectionImplMock, open())
            .WillByDefault(::testing::Return());
        ON_CALL(*p_connectionImplMock, addFrameListener(::testing::_))
            .WillByDefault(::testing::Return());

        Core::IWorkerPool::Assign(&(*workerPool));
        workerPool->Run();
    }

    void UseMockHdmiCecSourceRoot()
    {
        ON_CALL(service, ConfigLine())
            .WillByDefault(::testing::Return(string(R"({"root":{"mode":"Local"}})")));

        ON_CALL(comLinkMock, Instantiate(::testing::_, ::testing::_, ::testing::_))
            .WillByDefault(::testing::Invoke(
                [&](const RPC::Object&, const uint32_t, uint32_t&) -> void* {
                    return static_cast<Exchange::IHdmiCecSource*>(p_hdmiCecSourceMock);
                }));
    }

    virtual ~HdmiCecSourceTest() override
    {
        Core::IWorkerPool::Assign(nullptr);
        workerPool.Release();

        IarmBus::setImpl(nullptr);
        if (p_iarmBusImplMock != nullptr)
        {
            delete p_iarmBusImplMock;
            p_iarmBusImplMock = nullptr;
        }
        LibCCEC::setImpl(nullptr);
        if (p_libCCECImplMock != nullptr)
        {
            delete p_libCCECImplMock;
            p_libCCECImplMock = nullptr;
        }
        Connection::setImpl(nullptr);
        if (p_connectionImplMock != nullptr)
        {
            delete p_connectionImplMock;
            p_connectionImplMock = nullptr;
        }
        MessageEncoder::setImpl(nullptr);
        if (p_messageEncoderMock != nullptr)
        {
            delete p_messageEncoderMock;
            p_messageEncoderMock = nullptr;
        }

        if (p_serviceMock != nullptr)
        {
            delete p_serviceMock;
            p_serviceMock = nullptr;
        }

        if (p_hdmiCecSourceMock != nullptr)
        {
            delete p_hdmiCecSourceMock;
            p_hdmiCecSourceMock = nullptr;
        }

        Wraps::setImpl(nullptr);
        if (p_wrapsImplMock != nullptr)
        {
            delete p_wrapsImplMock;
            p_wrapsImplMock = nullptr;
        }

        TelemetryApi::setImpl(nullptr);
        if (p_telemetryApiImplMock != nullptr)
        {
            delete p_telemetryApiImplMock;
            p_telemetryApiImplMock = nullptr;
        }

        DeviceSettingsMock::Delete();
    }
};

class HdmiCecSourceInitializedTest : public HdmiCecSourceTest {
protected:
    HdmiCecSourceInitializedTest()
        : HdmiCecSourceTest()
    {
        system("ls -lh /etc/");
        removeFile("/etc/device.properties");
        system("ls -lh /etc/");
        createFile("/etc/device.properties", "RDK_PROFILE=STB");
        system("ls -lh /etc/");
        EXPECT_EQ(string(""), plugin->Initialize(&service));
        EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setEnabled"), _T("{\"enabled\": true}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));
    }
    virtual ~HdmiCecSourceInitializedTest() override
    {
            int lCounter = 0;
            while ((Plugin::HdmiCecSourceImplementation::_instance->deviceList[0].m_isOSDNameUpdated) && (lCounter < (2*10))) { //sleep for 2sec.
                        usleep (100 * 1000); //sleep for 100 milli sec
                        lCounter ++;
                }
            EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setEnabled"), _T("{\"enabled\": false}"), response));
            EXPECT_EQ(response, string("{\"success\":true}"));
            plugin->Deinitialize(&service);
	    removeFile("/etc/device.properties");
	    
    }
};


class HdmiCecSourceSettingsTest : public HdmiCecSourceTest {
protected:
    HdmiCecSourceSettingsTest()
        : HdmiCecSourceTest()
    {
        
    }
    virtual ~HdmiCecSourceSettingsTest() override
    {
        removeFile(CEC_SETTING_ENABLED_FILE);
    }
};

class HdmiCecSourceInitializedEventTest : public HdmiCecSourceInitializedTest {
protected:
    
    FactoriesImplementation factoriesImplementation;
    PLUGINHOST_DISPATCHER* dispatcher;
    Core::JSONRPC::Message message;
    std::atomic<int> m_activeThreadCalls{0};

    HdmiCecSourceInitializedEventTest()
        : HdmiCecSourceInitializedTest()
    {
        PluginHost::IFactories::Assign(&factoriesImplementation);

        dispatcher = static_cast<PLUGINHOST_DISPATCHER*>(
            plugin->QueryInterface(PLUGINHOST_DISPATCHER_ID));
        dispatcher->Activate(&service);

    }

    virtual ~HdmiCecSourceInitializedEventTest() override
    {
        // Wait for any detached threads from OnDisplayHDMIHotPlug to complete
        // by checking if mock methods are still being called
        auto timeout = std::chrono::milliseconds(2000);
        auto start = std::chrono::steady_clock::now();

        while (m_activeThreadCalls > 0 &&
               std::chrono::steady_clock::now() - start < timeout) {
            usleep(10 * 1000); // 10ms polling interval
        }

        // If timeout reached with active calls, log warning
        if (m_activeThreadCalls > 0) {
            fprintf(stderr, "WARNING: Test destructor timeout with %d active thread calls\n", 
                    m_activeThreadCalls.load());
        }

        dispatcher->Deactivate();
        dispatcher->Release();
        PluginHost::IFactories::Assign(nullptr);

    }
};

TEST_F(HdmiCecSourceInitializedTest, RegisteredMethods)
{

    removeFile("/etc/device.properties");
    createFile("/etc/device.properties", "RDK_PROFILE=STB");

    EXPECT_EQ(Core::ERROR_NONE, handler.Exists(_T("getActiveSourceStatus")));
    EXPECT_EQ(Core::ERROR_NONE, handler.Exists(_T("getDeviceList")));
    EXPECT_EQ(Core::ERROR_NONE, handler.Exists(_T("getEnabled")));
    EXPECT_EQ(Core::ERROR_NONE, handler.Exists(_T("getOSDName")));
    EXPECT_EQ(Core::ERROR_NONE, handler.Exists(_T("getOTPEnabled")));
    EXPECT_EQ(Core::ERROR_NONE, handler.Exists(_T("getVendorId")));
    EXPECT_EQ(Core::ERROR_NONE, handler.Exists(_T("performOTPAction")));
    EXPECT_EQ(Core::ERROR_NONE, handler.Exists(_T("sendKeyPressEvent")));
    EXPECT_EQ(Core::ERROR_NONE, handler.Exists(_T("sendStandbyMessage")));
    EXPECT_EQ(Core::ERROR_NONE, handler.Exists(_T("setEnabled")));
    EXPECT_EQ(Core::ERROR_NONE, handler.Exists(_T("setOSDName")));
    EXPECT_EQ(Core::ERROR_NONE, handler.Exists(_T("setOTPEnabled")));
    EXPECT_EQ(Core::ERROR_NONE, handler.Exists(_T("setVendorId")));

    removeFile("/etc/device.properties");

}

TEST_F(HdmiCecSourceInitializedTest, getEnabledTrue)
{
    //Get enabled just checks if CEC is on, which is a global variable.
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getEnabled"), _T(""), response));
    EXPECT_EQ(response, string("{\"enabled\":true,\"success\":true}"));

}

TEST_F(HdmiCecSourceInitializedTest, getActiveSourceStatusTrue)
{
    //SetsOTP to on.
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setOTPEnabled"), _T("{\"enabled\": true}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

    //Sets Activesource to true
        EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("performOTPAction"), _T("{\"enabled\": true}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));


    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getActiveSourceStatus"), _T(""), response));
    EXPECT_EQ(response, string("{\"status\":true,\"success\":true}"));


}
TEST_F(HdmiCecSourceInitializedTest, getActiveSourceStatusFalse)
{
    //ActiveSource is a local variable, no mocked functions to check.
    //Active source is false by default.
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getActiveSourceStatus"), _T(""), response));
    EXPECT_EQ(response, string("{\"status\":false,\"success\":true}"));
}


TEST_F(HdmiCecSourceInitializedTest, getDeviceList)
{
    int iCounter = 0;
    //Checking to see if one of the values has been filled in (as the rest get filled in at the same time, and waiting if its not.
    while ((!Plugin::HdmiCecSourceImplementation::_instance->deviceList[0].m_isOSDNameUpdated) && (iCounter < (2*10))) { //sleep for 2sec.
                usleep (100 * 1000); //sleep for 100 milli sec
                iCounter ++;
        }

    const char* val = "TEST";
    OSDName name = OSDName(val);
    SetOSDName osdName = SetOSDName(name);

    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    VendorID vendor(1,2,3);
    DeviceVendorID vendorid(vendor);

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());

    proc.process(osdName, header); //calls the process that sets osdName for LogicalAddress = 1
    proc.process(vendorid, header); //calls the process that sets vendorID for LogicalAddress = 1

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getDeviceList"), _T(""), response));

    EXPECT_EQ(response, string(_T("{\"numberofdevices\":14,\"deviceList\":[{\"logicalAddress\":1,\"vendorID\":\"123\",\"osdName\":\"TEST\"},{\"logicalAddress\":2,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":3,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":4,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":5,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":6,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":7,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":8,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":9,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":10,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":11,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":12,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":13,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":14,\"vendorID\":\"000\",\"osdName\":\"NA\"}],\"success\":true}")));


}

TEST_F(HdmiCecSourceInitializedTest, sendStandbyMessage)
{

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendStandbyMessage"), _T("{}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));
}

TEST_F(HdmiCecSourceInitializedTest, setOSDName)
{

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setOSDName"), _T("{\"name\": \"CUSTOM8 Tv\"}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getOSDName"), _T("{}"), response));
        EXPECT_EQ(response, string("{\"name\":\"CUSTOM8 Tv\",\"success\":true}"));
}

TEST_F(HdmiCecSourceInitializedTest, SetOSDName_EmptyString_Success)
{
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setOSDName"), _T("{\"name\": \"\"}"), response));
    EXPECT_EQ(response, string("{\"success\":true}"));

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getOSDName"), _T("{}"), response));
    EXPECT_EQ(response, string("{\"name\":\"\",\"success\":true}"));
}

TEST_F(HdmiCecSourceInitializedTest, setVendorId)
{

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setVendorId"), _T("{\"vendorid\": \"0x0019FB\"}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getVendorId"), _T("{}"), response));
        EXPECT_EQ(response, string("{\"vendorid\":\"019fb\",\"success\":true}"));

}

TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEventUp)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_VOLUME_UP );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 65}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));
}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent2)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_VOLUME_DOWN );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 66}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent3)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_MUTE );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 67}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));
}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent4)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_UP );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 1}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));
}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent5)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_DOWN );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 2}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent6)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_LEFT );
                return CECFrame::getInstance();
            }));

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 3}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));
}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent7)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_RIGHT );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 4}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent8)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_SELECT );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 0}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));
}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent9)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_HOME );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 9}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent10)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_BACK );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 13}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent11)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_NUM_0 );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 32}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent12)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_NUM_1 );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 33}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent13)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_NUM_2 );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 34}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent14)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_NUM_3 );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 35}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent15)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_NUM_4 );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 36}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent16)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_NUM_5 );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 37}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent17)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_NUM_6 );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 38}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent18)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_NUM_7 );
                return CECFrame::getInstance();
            }));

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 39}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent19)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_NUM_8 );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 40}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

}
TEST_F(HdmiCecSourceInitializedTest, sendKeyPressEvent20)
{
    ON_CALL(*p_messageEncoderMock, encode(::testing::Matcher<const UserControlPressed&>(::testing::_)))
            .WillByDefault(::testing::Invoke(
            [](const UserControlPressed& m) -> CECFrame&  {
                EXPECT_EQ(m.uiCommand.toInt(),UICommand::UI_COMMAND_NUM_9 );
                return CECFrame::getInstance();
            }));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 0, \"keyCode\": 41}"), response));
        EXPECT_EQ(response, string("{\"success\":true}"));

}

//Failing to remove file when triggered on github. There might be some kind of permission issue.
TEST_F(HdmiCecSourceTest, DISABLED_NotSupportedPlugin)
{
    system("ls -lh /etc/");
    removeFile("/etc/device.properties");
    system("ls -lh /etc/");
    EXPECT_EQ(string("Not supported"), plugin->Initialize(&service));
    createFile("/etc/device.properties", "RDK_PROFILE=TV");
    system("ls -lh /etc/");
    EXPECT_EQ(string("Not supported"), plugin->Initialize(&service));
    removeFile("/etc/device.properties");
    system("ls -lh /etc/");
    createFile("/etc/device.properties", "RDK_PROFILE=STB");
    system("ls -lh /etc/");
    EXPECT_EQ(string(""), plugin->Initialize(&service));
    plugin->Deinitialize(&service);
    removeFile("/etc/device.properties");
    system("ls -lh /etc/");
}

TEST_F(HdmiCecSourceTest, InitializeConfigureFailureCleanupAndReinitialize)
{
    createFile("/etc/device.properties", "RDK_PROFILE=STB");
    UseMockHdmiCecSourceRoot();

    EXPECT_CALL(*p_hdmiCecSourceMock, Configure(&service))
        .WillOnce(::testing::Return(Core::ERROR_GENERAL))
        .WillOnce(::testing::Return(Core::ERROR_NONE));
    EXPECT_CALL(*p_hdmiCecSourceMock, Register(::testing::_))
        .WillOnce(::testing::Return(Core::ERROR_NONE));
    EXPECT_CALL(*p_hdmiCecSourceMock, Unregister(::testing::_))
        .Times(2)
        .WillRepeatedly(::testing::Return(Core::ERROR_NONE));

    EXPECT_FALSE(plugin->Initialize(&service).empty());
    EXPECT_NE(Core::ERROR_NONE, handler.Exists(_T("getEnabled")));
    plugin->Deinitialize(&service);
    EXPECT_NE(Core::ERROR_NONE, handler.Exists(_T("getEnabled")));

    EXPECT_EQ(string(""), plugin->Initialize(&service));
    EXPECT_EQ(Core::ERROR_NONE, handler.Exists(_T("getEnabled")));
    plugin->Deinitialize(&service);
    EXPECT_NE(Core::ERROR_NONE, handler.Exists(_T("getEnabled")));
    removeFile("/etc/device.properties");
}

TEST_F(HdmiCecSourceTest, InitializeNotificationRegisterFailureCleanupAndReinitialize)
{
    createFile("/etc/device.properties", "RDK_PROFILE=STB");
    UseMockHdmiCecSourceRoot();

    EXPECT_CALL(*p_hdmiCecSourceMock, Configure(&service))
        .WillRepeatedly(::testing::Return(Core::ERROR_NONE));
    EXPECT_CALL(*p_hdmiCecSourceMock, Register(::testing::_))
        .WillOnce(::testing::Return(Core::ERROR_GENERAL))
        .WillOnce(::testing::Return(Core::ERROR_NONE));
    EXPECT_CALL(*p_hdmiCecSourceMock, Unregister(::testing::_))
        .Times(2)
        .WillRepeatedly(::testing::Return(Core::ERROR_NONE));

    EXPECT_FALSE(plugin->Initialize(&service).empty());
    EXPECT_NE(Core::ERROR_NONE, handler.Exists(_T("getEnabled")));
    plugin->Deinitialize(&service);
    EXPECT_NE(Core::ERROR_NONE, handler.Exists(_T("getEnabled")));

    EXPECT_EQ(string(""), plugin->Initialize(&service));
    EXPECT_EQ(Core::ERROR_NONE, handler.Exists(_T("getEnabled")));
    plugin->Deinitialize(&service);
    EXPECT_NE(Core::ERROR_NONE, handler.Exists(_T("getEnabled")));
    removeFile("/etc/device.properties");
}

TEST_F(HdmiCecSourceTest, ConfigurePowerManagerRegistrationFailure)
{
    auto& powerManager = PowerManagerMock::Mock();
    EXPECT_CALL(powerManager, Register(::testing::A<Exchange::IPowerManager::IModeChangedNotification*>()))
        .WillOnce(::testing::Return(Core::ERROR_GENERAL));
    EXPECT_CALL(powerManager, Unregister(::testing::A<const Exchange::IPowerManager::IModeChangedNotification*>()))
        .Times(0);

    {
        auto implementation = Core::ProxyType<Plugin::HdmiCecSourceImplementation>::Create();
        EXPECT_EQ(Core::ERROR_GENERAL, implementation->Configure(&service));
        EXPECT_FALSE(implementation->IsCecEnabled());
    }

    PowerManagerMock::Delete();
}

TEST_F(HdmiCecSourceTest, ConfigureIarmInitializationFailure)
{
    auto& powerManager = PowerManagerMock::Mock();
    EXPECT_CALL(*p_iarmBusImplMock, IARM_Bus_IsConnected(::testing::_, ::testing::_))
        .WillRepeatedly(::testing::Invoke(
            [](const char*, int* isRegistered) {
                *isRegistered = 0;
                return IARM_RESULT_SUCCESS;
            }));
    EXPECT_CALL(*p_iarmBusImplMock, IARM_Bus_Init(::testing::_))
        .Times(::testing::AtLeast(1))
        .WillRepeatedly(::testing::Return(IARM_RESULT_IPCCORE_FAIL));
    EXPECT_CALL(*p_iarmBusImplMock, IARM_Bus_Connect()).Times(0);
    EXPECT_CALL(powerManager, Register(::testing::A<Exchange::IPowerManager::IModeChangedNotification*>())).Times(0);

    {
        auto implementation = Core::ProxyType<Plugin::HdmiCecSourceImplementation>::Create();
        EXPECT_EQ(Core::ERROR_GENERAL, implementation->Configure(&service));
        EXPECT_FALSE(implementation->IsCecEnabled());
    }

    PowerManagerMock::Delete();
}

TEST_F(HdmiCecSourceTest, NotificationSnapshotRetainsListenerDuringUnregister)
{
    auto implementation = Core::ProxyType<Plugin::HdmiCecSourceImplementation>::Create();
    ReferenceCountedNotification removingListener;
    ReferenceCountedNotification remainingListener;
    uint32_t remainingCalls = 0;

    removingListener.SetCallback([&]() {
        EXPECT_EQ(Core::ERROR_NONE, implementation->Unregister(&removingListener));
        EXPECT_EQ(1u, removingListener.References());
    });
    remainingListener.SetCallback([&]() {
        ++remainingCalls;
    });

    EXPECT_EQ(Core::ERROR_NONE, implementation->Register(&removingListener));
    EXPECT_EQ(Core::ERROR_NONE, implementation->Register(&remainingListener));
    EXPECT_EQ(1u, removingListener.References());
    EXPECT_EQ(1u, remainingListener.References());

    implementation->SendStandbyMsgEvent(1);

    EXPECT_EQ(0u, removingListener.References());
    EXPECT_EQ(1u, remainingListener.References());
    EXPECT_EQ(1u, remainingCalls);
    EXPECT_EQ(Core::ERROR_NONE, implementation->Unregister(&remainingListener));
    EXPECT_EQ(0u, remainingListener.References());
}

TEST_F(HdmiCecSourceTest, NotificationSnapshotReleasesListenersAfterThrowingCallback)
{
    auto implementation = Core::ProxyType<Plugin::HdmiCecSourceImplementation>::Create();
    ReferenceCountedNotification throwingListener;
    ReferenceCountedNotification remainingListener;
    uint32_t remainingCalls = 0;

    throwingListener.SetCallback([&]() {
        EXPECT_EQ(Core::ERROR_NONE, implementation->Unregister(&throwingListener));
        EXPECT_EQ(1u, throwingListener.References());
        throw std::runtime_error("notification callback failed");
    });
    remainingListener.SetCallback([&]() {
        ++remainingCalls;
    });

    EXPECT_EQ(Core::ERROR_NONE, implementation->Register(&throwingListener));
    EXPECT_EQ(Core::ERROR_NONE, implementation->Register(&remainingListener));

    EXPECT_NO_THROW(implementation->SendStandbyMsgEvent(1));

    EXPECT_EQ(0u, throwingListener.References());
    EXPECT_EQ(1u, remainingListener.References());
    EXPECT_EQ(1u, remainingCalls);
    EXPECT_EQ(Core::ERROR_NONE, implementation->Unregister(&remainingListener));
    EXPECT_EQ(0u, remainingListener.References());
}

TEST_F(HdmiCecSourceInitializedTest, GetInformation)
{
    EXPECT_EQ("This HdmiCecSource PLugin Facilitates the HDMI CEC Source Control", plugin->Information());
}

TEST_F(HdmiCecSourceInitializedTest, activeSourceProcess)
{
    int iCounter = 0;
    while ((!Plugin::HdmiCecSourceImplementation::_instance->deviceList[0].m_isOSDNameUpdated) && (iCounter < (2*10))) { //sleep for 2sec.
        usleep (100 * 1000); //sleep for 100 milli sec
        iCounter ++;
}


    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    PhysicalAddress physicalAddress(0x0F,0x0F,0x0F,0x0F);
    PhysicalAddress physicalAddress2(1,2,3,4);
    ActiveSource activeSource(physicalAddress);
    ActiveSource activeSource2(physicalAddress2);


    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(activeSource2, header);
    proc.process(activeSource, header); 

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getDeviceList"), _T(""), response));

    EXPECT_EQ(response, string(_T("{\"numberofdevices\":14,\"deviceList\":[{\"logicalAddress\":1,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":2,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":3,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":4,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":5,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":6,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":7,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":8,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":9,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":10,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":11,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":12,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":13,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":14,\"vendorID\":\"000\",\"osdName\":\"NA\"}],\"success\":true}")));


}

TEST_F(HdmiCecSourceInitializedEventTest, requestActiveSourceProccess){

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setOTPEnabled"), _T("{\"enabled\": true}"), response));
    EXPECT_EQ(response, string("{\"success\":true}"));

    //Sets Activesource to true
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("performOTPAction"), _T("{\"enabled\": true}"), response));
    EXPECT_EQ(response, string("{\"success\":true}"));


    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .WillRepeatedly(::testing::Invoke(
        [&](const LogicalAddress &to, const CECFrame &frame) {
           EXPECT_EQ(to.toInt(), 15);
        }));


    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    RequestActiveSource requestActiveSource;


    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(requestActiveSource, header); 
    
}

TEST_F(HdmiCecSourceInitializedEventTest, standyProcess){
    Core::Sink<NotificationHandler> notification;
    uint32_t signalled = false;
    p_hdmiCecSourceMock->Register(&notification);

    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    Standby standby;

    

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(standby, header);

    signalled = notification.WaitForRequestStatus(JSON_TIMEOUT, HdmiCecSource_StandbyMessageReceived);

    EXPECT_TRUE(signalled);
}


TEST_F(HdmiCecSourceInitializedEventTest, requestGetCECVersionProcess){

    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .WillRepeatedly(::testing::Invoke(
        [&](const LogicalAddress &to, const CECFrame &frame) {
           EXPECT_EQ(to.toInt(), 1);
        }));


    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    GetCECVersion getCecVersion;


    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(getCecVersion, header); 
    
}


TEST_F(HdmiCecSourceInitializedEventTest, CecVersionProcess){
    int iCounter = 0;
    while ((!Plugin::HdmiCecSourceImplementation::_instance->deviceList[0].m_isOSDNameUpdated) && (iCounter < (2*10))) { //sleep for 2sec.
        usleep (100 * 1000); //sleep for 100 milli sec
        iCounter ++;
}
    

    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    CECVersion cecVersion(Version::V_1_4);


    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(cecVersion, header); 

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getDeviceList"), _T(""), response));

    EXPECT_EQ(response, string(_T("{\"numberofdevices\":14,\"deviceList\":[{\"logicalAddress\":1,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":2,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":3,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":4,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":5,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":6,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":7,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":8,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":9,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":10,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":11,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":12,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":13,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":14,\"vendorID\":\"000\",\"osdName\":\"NA\"}],\"success\":true}")));

}

TEST_F(HdmiCecSourceInitializedEventTest, giveOSDNameProcess){

    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .WillRepeatedly(::testing::Invoke(
        [&](const LogicalAddress &to, const CECFrame &frame) {
           EXPECT_EQ(to.toInt(), 1);
        }));


    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    GiveOSDName giveOSDName;


    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(giveOSDName, header); 
    
}

TEST_F(HdmiCecSourceInitializedEventTest, givePhysicalAddressProcess){

    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .WillRepeatedly(::testing::Invoke(
        [&](const LogicalAddress &to, const CECFrame &frame) {
           EXPECT_EQ(to.toInt(), 15);
        }));


    Header header;
    header.from = LogicalAddress(15); //specifies with logicalAddress in the deviceList we're using

    GivePhysicalAddress givePhysicalAddress;


    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(givePhysicalAddress, header); 
    
}

TEST_F(HdmiCecSourceInitializedEventTest, giveDeviceVendorIdProcess){

    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .WillRepeatedly(::testing::Invoke(
        [&](const LogicalAddress &to, const CECFrame &frame) {
           EXPECT_EQ(to.toInt(), 15);
        }));


    Header header;
    header.from = LogicalAddress(15); //specifies with logicalAddress in the deviceList we're using

    GiveDeviceVendorID giveDeviceVendorID;


    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(giveDeviceVendorID, header); 
    
}

TEST_F(HdmiCecSourceInitializedEventTest, setOSDNameProcess){
    Core::Sink<NotificationHandler> notification;
    uint32_t signalled = false;
    p_hdmiCecSourceMock->Register(&notification);

    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    OSDName osdName("Test");

    SetOSDName setOSDName(osdName);

    

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(setOSDName, header);

    signalled = notification.WaitForRequestStatus(JSON_TIMEOUT, HdmiCecSource_OnDeviceInfoUpdated);

    EXPECT_TRUE(signalled);
}

TEST_F(HdmiCecSourceInitializedEventTest, routingChangeProcess){
    int iCounter = 0;
    while ((!Plugin::HdmiCecSourceImplementation::_instance->deviceList[0].m_isOSDNameUpdated) && (iCounter < (2*10))) { //sleep for 2sec.
        usleep (100 * 1000); //sleep for 100 milli sec
        iCounter ++;
    }
    Core::Sink<NotificationHandler> notification;
    uint32_t signalled = false;
    p_hdmiCecSourceMock->Register(&notification);

    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using
    PhysicalAddress physicalAddress(0x0F,0x0F,0x0F,0x0F);
    PhysicalAddress physicalAddress2(1,2,3,4);

    RoutingChange routingChange(physicalAddress,physicalAddress2);

    

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(routingChange, header);

    signalled = notification.WaitForRequestStatus(JSON_TIMEOUT, HdmiCecSource_OnActiveSourceStatusUpdated);

    EXPECT_TRUE(signalled);
}

TEST_F(HdmiCecSourceInitializedEventTest, routingInformationProcess){
    int iCounter = 0;
    while ((!Plugin::HdmiCecSourceImplementation::_instance->deviceList[0].m_isOSDNameUpdated) && (iCounter < (2*10))) { //sleep for 2sec.
        usleep (100 * 1000); //sleep for 100 milli sec
        iCounter ++;
    }
    Core::Sink<NotificationHandler> notification;
    uint32_t signalled = false;
    p_hdmiCecSourceMock->Register(&notification);

    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    RoutingInformation routingInformation;

    

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(routingInformation, header);

    signalled = notification.WaitForRequestStatus(JSON_TIMEOUT, HdmiCecSource_OnActiveSourceStatusUpdated);

    EXPECT_TRUE(signalled);
}

TEST_F(HdmiCecSourceInitializedEventTest, setStreamPathProcess){
    int iCounter = 0;
    while ((!Plugin::HdmiCecSourceImplementation::_instance->deviceList[0].m_isOSDNameUpdated) && (iCounter < (2*10))) { //sleep for 2sec.
        usleep (100 * 1000); //sleep for 100 milli sec
        iCounter ++;
    }
    Core::Sink<NotificationHandler> notification;
    uint32_t signalled = false;
    p_hdmiCecSourceMock->Register(&notification);

    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    PhysicalAddress physicalAddress(0x0F,0x0F,0x0F,0x0F);

    SetStreamPath setStreamPath(physicalAddress);

    

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(setStreamPath, header);

    signalled = notification.WaitForRequestStatus(JSON_TIMEOUT, HdmiCecSource_OnActiveSourceStatusUpdated);

    EXPECT_TRUE(signalled);
}

TEST_F(HdmiCecSourceInitializedEventTest, reportPhysicalAddressProcess){

    int iCounter = 0;
    while ((!Plugin::HdmiCecSourceImplementation::_instance->deviceList[0].m_isOSDNameUpdated) && (iCounter < (2*10))) { //sleep for 2sec.
        usleep (100 * 1000); //sleep for 100 milli sec
        iCounter ++;
    }


    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    PhysicalAddress physicalAddress(0x0F,0x0F,0x0F,0x0F);
    DeviceType deviceType(1);

    ReportPhysicalAddress reportPhysicalAddress(physicalAddress, deviceType);


    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(reportPhysicalAddress, header); 

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getDeviceList"), _T(""), response));

    EXPECT_EQ(response, string(_T("{\"numberofdevices\":14,\"deviceList\":[{\"logicalAddress\":1,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":2,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":3,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":4,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":5,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":6,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":7,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":8,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":9,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":10,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":11,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":12,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":13,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":14,\"vendorID\":\"000\",\"osdName\":\"NA\"}],\"success\":true}")));

    
}


TEST_F(HdmiCecSourceInitializedEventTest, deviceVendorIDProcess){

    int iCounter = 0;
    while ((!Plugin::HdmiCecSourceImplementation::_instance->deviceList[0].m_isOSDNameUpdated) && (iCounter < (2*10))) { //sleep for 2sec.
        usleep (100 * 1000); //sleep for 100 milli sec
        iCounter ++;
    }
    Core::Sink<NotificationHandler> notification;
    uint32_t signalled = false;
    p_hdmiCecSourceMock->Register(&notification);

    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using


    VendorID vendorID(1,2,3);

    DeviceVendorID deviceVendorID(vendorID);

    

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(deviceVendorID, header);

    signalled = notification.WaitForRequestStatus(JSON_TIMEOUT, HdmiCecSource_OnDeviceInfoUpdated);

    EXPECT_TRUE(signalled);
}


TEST_F(HdmiCecSourceInitializedEventTest, GiveDevicePowerStatusProcess){

    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .WillRepeatedly(::testing::Invoke(
        [&](const LogicalAddress &to, const CECFrame &frame) {
           EXPECT_EQ(to.toInt(), 1);
        }));


    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    GiveDevicePowerStatus deviceDevicePowerStatus;


    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(deviceDevicePowerStatus, header); 
    
}

TEST_F(HdmiCecSourceInitializedEventTest, reportPowerStatusProcess){

    int iCounter = 0;
    while ((!Plugin::HdmiCecSourceImplementation::_instance->deviceList[0].m_isOSDNameUpdated) && (iCounter < (2*10))) { //sleep for 2sec.
        usleep (100 * 1000); //sleep for 100 milli sec
        iCounter ++;
    }


    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using
    PowerStatus powerStatus(0);

    ReportPowerStatus reportPowerStatus(powerStatus);


    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(reportPowerStatus, header); 

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getDeviceList"), _T(""), response));

    EXPECT_EQ(response, string(_T("{\"numberofdevices\":14,\"deviceList\":[{\"logicalAddress\":1,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":2,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":3,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":4,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":5,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":6,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":7,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":8,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":9,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":10,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":11,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":12,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":13,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":14,\"vendorID\":\"000\",\"osdName\":\"NA\"}],\"success\":true}")));

    
}

TEST_F(HdmiCecSourceInitializedEventTest, userControlPressedProcess){
    Core::Sink<NotificationHandler> notification;
    uint32_t signalled = false;
    p_hdmiCecSourceMock->Register(&notification);

    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    UserControlPressed userControlPressed(UICommand::UI_COMMAND_VOLUME_UP);

    

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(userControlPressed, header);

    signalled = notification.WaitForRequestStatus(JSON_TIMEOUT, HdmiCecSource_OnKeyPressEvent);

    EXPECT_TRUE(signalled);
}

TEST_F(HdmiCecSourceInitializedEventTest, userControlReleasedrocess){
    Core::Sink<NotificationHandler> notification;
    uint32_t signalled = false;
    p_hdmiCecSourceMock->Register(&notification);

    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    UserControlReleased userControlReleased;

    

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(userControlReleased, header);

    signalled = notification.WaitForRequestStatus(JSON_TIMEOUT, HdmiCecSource_OnKeyReleaseEvent);

    EXPECT_TRUE(signalled);
}

TEST_F(HdmiCecSourceInitializedEventTest, abortProcess){

    int iCounter = 0;
    while ((!Plugin::HdmiCecSourceImplementation::_instance->deviceList[0].m_isOSDNameUpdated) && (iCounter < (2*10))) { //sleep for 2sec.
        usleep (100 * 1000); //sleep for 100 milli sec
        iCounter ++;
    }


    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    Abort abort;


    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    proc.process(abort, header); 

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getDeviceList"), _T(""), response));

    EXPECT_EQ(response, string(_T("{\"numberofdevices\":14,\"deviceList\":[{\"logicalAddress\":1,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":2,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":3,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":4,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":5,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":6,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":7,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":8,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":9,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":10,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":11,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":12,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":13,\"vendorID\":\"000\",\"osdName\":\"NA\"},{\"logicalAddress\":14,\"vendorID\":\"000\",\"osdName\":\"NA\"}],\"success\":true}")));

}

TEST_F(HdmiCecSourceInitializedEventTest, hdmiEventHandler_connect)
{
    int iCounter = 0;
    while ((!Plugin::HdmiCecSourceImplementation::_instance->deviceList[0].m_isOSDNameUpdated) && (iCounter < (2*10))) { //sleep for 2sec.
        usleep (100 * 1000); //sleep for 100 milli sec
        iCounter ++;
    }

    EVENT_SUBSCRIBE(0, _T("onHdmiHotPlug"), _T("client.events.onHdmiHotPlug"), message);

    EXPECT_NO_THROW(dsDisplayNotification->OnDisplayHDMIHotPlug(Exchange::IDeviceSettingsDisplay::DS_DISPLAY_EVENT_CONNECTED));

    EVENT_UNSUBSCRIBE(0, _T("onHdmiHotPlug"), _T("client.events.onHdmiHotPlug"), message);
}

TEST_F(HdmiCecSourceInitializedEventTest, hdmiEventHandler_disconnect)
{
    int iCounter = 0;
    while ((!Plugin::HdmiCecSourceImplementation::_instance->deviceList[0].m_isOSDNameUpdated) && (iCounter < (2*10))) { //sleep for 2sec.
        usleep (100 * 1000); //sleep for 100 milli sec
        iCounter ++;
    }
  
    EVENT_SUBSCRIBE(0, _T("onHdmiHotPlug"), _T("client.events.onHdmiHotPlug"), message);

    EXPECT_NO_THROW(dsDisplayNotification->OnDisplayHDMIHotPlug(Exchange::IDeviceSettingsDisplay::DS_DISPLAY_EVENT_DISCONNECTED));

    EVENT_UNSUBSCRIBE(0, _T("onHdmiHotPlug"), _T("client.events.onHdmiHotPlug"), message);
}


TEST_F(HdmiCecSourceInitializedEventTest, powerModeChanged)
{
    EXPECT_CALL(*p_libCCECImplMock, getLogicalAddress(::testing::_))
    .WillRepeatedly(::testing::Invoke(
        [&](int devType) {
           EXPECT_EQ(devType, 1);
           return 0;
        }));

    Plugin::HdmiCecSourceImplementation::_instance->onPowerModeChanged(WPEFramework::Exchange::IPowerManager::POWER_STATE_OFF, WPEFramework::Exchange::IPowerManager::POWER_STATE_ON);
}

TEST_F(HdmiCecSourceInitializedTest, SendKeyPressEvent_Failure1)
{
    EXPECT_EQ(Core::ERROR_GENERAL, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"logicalAddress\": 1000, \"keyCode\": 65}"), response));
}

TEST_F(HdmiCecSourceInitializedTest, SendKeyPressEvent_Failure2)
{
    EXPECT_EQ(Core::ERROR_NOT_SUPPORTED, handler.Invoke(connection, _T("sendKeyPressEvent"), _T("{\"keyCode\":102}"), response));
}

// setVendorId/getVendorId tests
TEST_F(HdmiCecSourceInitializedTest, SetVendorId_Success)
{
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setVendorId"), _T("{\"vendorid\": \"0x0019FB\"}"), response));
    EXPECT_TRUE(response.find("\"success\":true") != string::npos);

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getVendorId"), _T("{}"), response));
    EXPECT_TRUE(response.find("{\"vendorid\":\"019fb\",\"success\":true}") != string::npos);
}

TEST_F(HdmiCecSourceInitializedTest, SetVendorId_Failure1)
{
	EXPECT_EQ(Core::ERROR_GENERAL, handler.Invoke(connection, _T("setVendorId"), _T("{\"vendorid\": \"\"}"), response));
}

TEST_F(HdmiCecSourceInitializedTest, SetVendorId_Exception)
{
	EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setVendorId"), _T("{\"vendorid\": \"INVALID\"}"), response));
}

TEST_F(HdmiCecSourceInitializedTest, GetVendorId_Success)
{
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setVendorId"), _T("{\"vendorid\": \"0x0019FB\"}"), response));
    EXPECT_TRUE(response.find("\"success\":true") != string::npos);
    
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getVendorId"), _T("{}"), response));
    EXPECT_TRUE(response.find("{\"vendorid\":\"019fb\",\"success\":true}") != string::npos);
}

// getOTPEnabled/setOTPEnabled tests
TEST_F(HdmiCecSourceInitializedTest, SetOTPEnabled_True)
{
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setOTPEnabled"), _T("{\"enabled\":true}"), response));
    EXPECT_TRUE(response.find("\"success\":true") != string::npos);
}

TEST_F(HdmiCecSourceInitializedTest, SetOTPEnabled_False)
{
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setOTPEnabled"), _T("{\"enabled\":false}"), response));
    EXPECT_TRUE(response.find("\"success\":true") != string::npos);
}

TEST_F(HdmiCecSourceInitializedTest, GetOTPEnabled_True)
{
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setOTPEnabled"), _T("{\"enabled\":true}"), response));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getOTPEnabled"), _T("{}"), response));
    EXPECT_TRUE(response.find("\"success\":true") != string::npos);
    EXPECT_TRUE(response.find("\"enabled\":true") != string::npos);
}

TEST_F(HdmiCecSourceInitializedTest, GetOTPEnabled_False)
{
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setOTPEnabled"), _T("{\"enabled\":false}"), response));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("getOTPEnabled"), _T("{}"), response));
    EXPECT_TRUE(response.find("\"success\":true") != string::npos);
    EXPECT_TRUE(response.find("\"enabled\":false") != string::npos);
}

// performOTPAction test
TEST_F(HdmiCecSourceInitializedTest, PerformOTPAction_Success)
{
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setOTPEnabled"), _T("{\"enabled\":true}"), response));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("performOTPAction"), _T("{\"enabled\":true}"), response));
    EXPECT_TRUE(response.find("\"success\":true") != string::npos);
}

TEST_F(HdmiCecSourceInitializedTest, PerformOTPAction_Failure)
{
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setOTPEnabled"), _T("{\"enabled\":false}"), response));
    EXPECT_EQ(Core::ERROR_GENERAL, handler.Invoke(connection, _T("performOTPAction"), _T("{\"enabled\":true}"), response));
}

TEST_F(HdmiCecSourceInitializedEventTest, HdmiCecSourceFrameListener_notify_GetCECVersionMessage){

    int iCounter = 0;
    while ((!Plugin::HdmiCecSourceImplementation::_instance->deviceList[0].m_isOSDNameUpdated) && (iCounter < (2*10))) { //sleep for 2sec.
        usleep (100 * 1000); //sleep for 100 milli sec
        iCounter ++;
    }
    Core::Sink<NotificationHandler> notification;
    p_hdmiCecSourceMock->Register(&notification);

    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using
    
    CECFrame cecFrame;
    cecFrame.push_back(0x04); // Source: TV (1), Destination: Recorder 1 (4)
    cecFrame.push_back(0x9F); // Get CEC Version
   
    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    Plugin::HdmiCecSourceFrameListener cecSrcFrameListener(proc);
    EXPECT_NO_THROW(cecSrcFrameListener.notify(cecFrame));
}


TEST_F(HdmiCecSourceInitializedEventTest, requestActiveSourceProcess_failure){

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setOTPEnabled"), _T("{\"enabled\": true}"), response));
    EXPECT_EQ(response, string("{\"success\":true}"));

    //Sets Activesource to true
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("performOTPAction"), _T("{\"enabled\": true}"), response));
    EXPECT_EQ(response, string("{\"success\":true}"));

    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .WillRepeatedly(::testing::Throw(std::runtime_error("sendTo failed")));

    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    RequestActiveSource requestActiveSource;

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    EXPECT_NO_THROW(proc.process(requestActiveSource, header)); 
}

TEST_F(HdmiCecSourceInitializedEventTest, standbyProcess_failure){
    Core::Sink<NotificationHandler> notification;

    p_hdmiCecSourceMock->Register(&notification);

    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .WillRepeatedly(::testing::Throw(std::runtime_error("sendTo failed")));

    Standby standby;

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    EXPECT_NO_THROW(proc.process(standby, header));
}


TEST_F(HdmiCecSourceInitializedEventTest, giveOSDNameProcess_sendfailure){

    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .WillRepeatedly(::testing::Throw(std::runtime_error("sendTo failed")));

    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    GiveOSDName giveOSDName;

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    EXPECT_NO_THROW(proc.process(giveOSDName, header)); 
    
}

TEST_F(HdmiCecSourceInitializedEventTest, givePhysicalAddressProcess_sendfailure){

    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .WillRepeatedly(::testing::Throw(std::runtime_error("sendTo failed")));

    Header header;
    header.from = LogicalAddress(15); //specifies with logicalAddress in the deviceList we're using

    GivePhysicalAddress givePhysicalAddress;

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    EXPECT_NO_THROW(proc.process(givePhysicalAddress, header));     
}

TEST_F(HdmiCecSourceInitializedEventTest, giveDeviceVendorIdProcess_sendfailure){

    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .WillRepeatedly(::testing::Throw(std::runtime_error("sendTo failed")));

    Header header;
    header.from = LogicalAddress(15); //specifies with logicalAddress in the deviceList we're using

    GiveDeviceVendorID giveDeviceVendorID;

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    EXPECT_NO_THROW(proc.process(giveDeviceVendorID, header));     
}

TEST_F(HdmiCecSourceInitializedEventTest, GiveDevicePowerStatusProcess_sendfailure){

    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .WillRepeatedly(::testing::Throw(std::runtime_error("sendTo failed")));

    Header header;
    header.from = LogicalAddress(1); //specifies with logicalAddress in the deviceList we're using

    GiveDevicePowerStatus deviceDevicePowerStatus;

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    EXPECT_NO_THROW(proc.process(deviceDevicePowerStatus, header));  
}

TEST_F(HdmiCecSourceInitializedEventTest, FeatureAbortMessage)
{ 
    
    uint8_t broadcastFeatureAbortFrame[] = { 0x4F, 0x00, 0x9F, 0x00 };
    CECFrame frame(broadcastFeatureAbortFrame, sizeof(broadcastFeatureAbortFrame)); 

    FeatureAbort featureAbort(broadcastFeatureAbortFrame, 0);
    Header header;
    header.from = LogicalAddress(LogicalAddress::TV);
    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());

    EXPECT_NO_THROW(proc.process(featureAbort, header));
}

TEST_F(HdmiCecSourceInitializedEventTest, abortProcess_sendfailure)
{
    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
        .WillRepeatedly(::testing::Throw(std::runtime_error("sendTo failed")));

    Header header;
    header.from = LogicalAddress(LogicalAddress::TV);

    Abort abort;

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    EXPECT_NO_THROW(proc.process(abort, header));
}

TEST_F(HdmiCecSourceInitializedEventTest, pollingProcess_success)
{
    Header header;
    header.from = LogicalAddress(1);

    Polling polling;

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    EXPECT_NO_THROW(proc.process(polling, header));
}

TEST_F(HdmiCecSourceInitializedTest, sendStandbyMessage_connectionFailure)
{
    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .WillRepeatedly(::testing::Throw(std::runtime_error("sendTo failed")));

    EXPECT_EQ(Core::ERROR_GENERAL, handler.Invoke(connection, _T("sendStandbyMessage"), _T("{}"), response));
}

TEST_F(HdmiCecSourceInitializedTest, sendStandbyMessage_NoConnection)
{
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setEnabled"), _T("{\"enabled\": false}"), response));
    EXPECT_EQ(Core::ERROR_GENERAL, handler.Invoke(connection, _T("sendStandbyMessage"), _T("{}"), response));
}

TEST_F(HdmiCecSourceSettingsTest, loadSettings_FileExists_AllParametersPresent)
{
    CreateCecSettingsFile(CEC_SETTING_ENABLED_FILE, true, true, "TestDevice", 0x0019FB);
    EXPECT_EQ(string(""), plugin->Initialize(&service));
    usleep (1000 * 1000); //sleep for 1000 milli sec
    
    plugin->Deinitialize(&service);
}

TEST_F(HdmiCecSourceSettingsTest, loadSettings_FileExists_AllParametersPresent1)
{
    CreateCecSettingsFile(CEC_SETTING_ENABLED_FILE, false, false, "TestDevice", 0x123456);
    EXPECT_EQ(string(""), plugin->Initialize(&service));
    usleep (1000 * 1000); //sleep for 1000 milli sec

    plugin->Deinitialize(&service);

}

TEST_F(HdmiCecSourceSettingsTest, loadSettings_FileExists_NoParametersPresent)
{
    CreateCecSettingsFileNoParams(CEC_SETTING_ENABLED_FILE);
    EXPECT_EQ(string(""), plugin->Initialize(&service));
    usleep (1000 * 1000); //sleep for 1000 milli sec

    plugin->Deinitialize(&service);
}

TEST_F(HdmiCecSourceSettingsTest, HdmiCecSourceInitialize_UnsupportedProfile)
{
    removeFile("/etc/device.properties");
    createFile("/etc/device.properties", "RDK_PROFILE=TV");

    EXPECT_EQ(string("Not supported"), plugin->Initialize(&service));
    usleep (500 * 1000); //sleep for 500 milli sec
    plugin->Deinitialize(&service);
}

TEST_F(HdmiCecSourceInitializedEventTest, pingDeviceUpdateList_Failure)
{
    EVENT_SUBSCRIBE(0, _T("onHdmiHotPlug"), _T("client.events.onHdmiHotPlug"), message);

    EXPECT_NO_THROW(dsDisplayNotification->OnDisplayHDMIHotPlug(Exchange::IDeviceSettingsDisplay::DS_DISPLAY_EVENT_DISCONNECTED));

    EVENT_UNSUBSCRIBE(0, _T("onHdmiHotPlug"), _T("client.events.onHdmiHotPlug"), message);
}

TEST_F(HdmiCecSourceInitializedEventTest, pingDeviceUpdateList_IOException)
{
    EVENT_SUBSCRIBE(0, _T("onHdmiHotPlug"), _T("client.events.onHdmiHotPlug"), message);

    EXPECT_NO_THROW(dsDisplayNotification->OnDisplayHDMIHotPlug(Exchange::IDeviceSettingsDisplay::DS_DISPLAY_EVENT_CONNECTED));

    EVENT_UNSUBSCRIBE(0, _T("onHdmiHotPlug"), _T("client.events.onHdmiHotPlug"), message);
}

TEST_F(HdmiCecSourceInitializedEventTest, hdmiEventHandler_connect_ExceptionHandling)
{
    int iCounter = 0;
    while ((!Plugin::HdmiCecSourceImplementation::_instance->deviceList[0].m_isOSDNameUpdated) && (iCounter < (2*10))) { //sleep for 2sec.
        usleep (100 * 1000);
        iCounter++;
    }

    // Expect sendTo to be called during connection (ReportPhysicalAddress and DeviceVendorID)
    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .Times(::testing::AtLeast(1))
    .WillRepeatedly(::testing::Throw(std::runtime_error("sendTo failed")));

    EVENT_SUBSCRIBE(0, _T("onHdmiHotPlug"), _T("client.events.onHdmiHotPlug"), message);

    EXPECT_NO_THROW(dsDisplayNotification->OnDisplayHDMIHotPlug(Exchange::IDeviceSettingsDisplay::DS_DISPLAY_EVENT_CONNECTED));

    EVENT_UNSUBSCRIBE(0, _T("onHdmiHotPlug"), _T("client.events.onHdmiHotPlug"), message);
}

TEST_F(HdmiCecSourceInitializedTest, PerformOTPAction_ExceptionHandling)
{
    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .WillOnce(::testing::Throw(std::runtime_error("sendTo failed")));

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setOTPEnabled"), _T("{\"enabled\":true}"), response));
    EXPECT_EQ(Core::ERROR_GENERAL, handler.Invoke(connection, _T("performOTPAction"), _T("{\"enabled\":true}"), response));
}

TEST_F(HdmiCecSourceInitializedTest, PerformOTPAction_NoConnection)
{
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setOTPEnabled"), _T("{\"enabled\":false}"), response));
    EXPECT_EQ(Core::ERROR_GENERAL, handler.Invoke(connection, _T("performOTPAction"), _T("{}"), response));
}

TEST_F(HdmiCecSourceInitializedEventTest, powerModeChanged_ExceptionHandling)
{
    EXPECT_CALL(*p_libCCECImplMock, getLogicalAddress(::testing::_))
    .WillOnce(::testing::Throw(std::runtime_error("Invalid state")));

    Plugin::HdmiCecSourceImplementation::_instance->onPowerModeChanged(WPEFramework::Exchange::IPowerManager::POWER_STATE_OFF, WPEFramework::Exchange::IPowerManager::POWER_STATE_ON);
}

TEST_F(HdmiCecSourceInitializedEventTest, CECEnable_ExceptionHandling)
{
    EXPECT_CALL(*p_libCCECImplMock, getPhysicalAddress(::testing::_))
    .WillOnce(::testing::Throw(std::runtime_error("Invalid state")));

    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setEnabled"), _T("{\"enabled\": false}"), response));
    EXPECT_EQ(Core::ERROR_NONE, handler.Invoke(connection, _T("setEnabled"), _T("{\"enabled\": true}"), response));
}

TEST_F(HdmiCecSourceInitializedTest, removeDevice_unspecifiedDevice)
{
    EXPECT_NO_THROW(Plugin::HdmiCecSourceImplementation::_instance->removeDevice(30));
}

TEST_F(HdmiCecSourceInitializedTest, addDevice_unspecifiedDevice)
{
    EXPECT_NO_THROW(Plugin::HdmiCecSourceImplementation::_instance->addDevice(30));
}

TEST_F(HdmiCecSourceInitializedEventTest, SetLgTV){

    EVENT_SUBSCRIBE(0, _T("onHdmiHotPlug"), _T("client.events.onHdmiHotPlug"), message);

    EXPECT_NO_THROW(dsDisplayNotification->OnDisplayHDMIHotPlug(Exchange::IDeviceSettingsDisplay::DS_DISPLAY_EVENT_CONNECTED));

    EVENT_UNSUBSCRIBE(0, _T("onHdmiHotPlug"), _T("client.events.onHdmiHotPlug"), message);
}

TEST_F(HdmiCecSourceInitializedEventTest, giveDeviceVendorIdProcess_LGTV){

    EXPECT_CALL(*p_connectionImplMock, sendTo(::testing::_, ::testing::_))
    .WillRepeatedly(::testing::Invoke(
        [&](const LogicalAddress &to, const CECFrame &frame) {
           EXPECT_EQ(to.toInt(), 15);
        }));
    
    EVENT_SUBSCRIBE(0, _T("onHdmiHotPlug"), _T("client.events.onHdmiHotPlug"), message);

    EXPECT_NO_THROW(dsDisplayNotification->OnDisplayHDMIHotPlug(Exchange::IDeviceSettingsDisplay::DS_DISPLAY_EVENT_CONNECTED));

    EVENT_UNSUBSCRIBE(0, _T("onHdmiHotPlug"), _T("client.events.onHdmiHotPlug"), message);

    Header header;
    header.from = LogicalAddress(15); //specifies with logicalAddress in the deviceList we're using

    GiveDeviceVendorID giveDeviceVendorID;

    Plugin::HdmiCecSourceProcessor proc(Connection::getInstance());
    EXPECT_NO_THROW(proc.process(giveDeviceVendorID, header));     
}

