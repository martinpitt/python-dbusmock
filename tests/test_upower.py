# SPDX-License-Identifier: LGPL-3.0-or-later

__author__ = "Martin Pitt"
__copyright__ = """
(c) 2012 Canonical Ltd.
(c) 2017 - 2022 Martin Pitt <martin@piware.de>
"""

import fcntl
import os
import shutil
import subprocess
import sys
import time
import tracemalloc
import unittest

import dbus

import dbusmock
from dbusmock.templates.upower import BUS_NAME, DEVICE_IFACE

UP_DEVICE_LEVEL_UNKNOWN = 0
UP_DEVICE_LEVEL_NONE = 1

tracemalloc.start(25)
have_upower = shutil.which("upower")


@unittest.skipUnless(have_upower, "upower not installed")
class TestUPower(dbusmock.DBusTestCase):
    """Test mocking upowerd"""

    @classmethod
    def setUpClass(cls):
        cls.start_system_bus()
        cls.dbus_con = cls.get_dbus(True)

    def setUp(self):
        self.p_mock, self.obj_upower = self.spawn_server_template(
            "upower",
            {
                "OnBattery": True,
                "HibernateAllowed": False,
                "GetCriticalAction": "Suspend",
            },
            stdout=subprocess.PIPE,
        )
        self.addCleanup(self.p_mock.wait)
        self.addCleanup(self.p_mock.terminate)
        self.addCleanup(self.p_mock.stdout.close)
        # set log to nonblocking
        flags = fcntl.fcntl(self.p_mock.stdout, fcntl.F_GETFL)
        fcntl.fcntl(self.p_mock.stdout, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        self.dbusmock = dbus.Interface(self.obj_upower, dbusmock.MOCK_IFACE)

    def test_no_devices(self):
        out = subprocess.check_output(["upower", "--dump"], text=True)
        self.assertIn("/DisplayDevice\n", out)
        # should not have any other device
        for line in out.splitlines():
            if line.endswith("/DisplayDevice"):
                continue
            self.assertNotIn("Device", line)
        self.assertRegex(out, "on-battery:\\s+yes")
        self.assertRegex(out, "lid-is-present:\\s+yes")
        self.assertRegex(out, "daemon-version:\\s+0.99")
        self.assertRegex(out, "critical-action:\\s+Suspend")
        self.assertNotIn("can-suspend", out)

    def test_one_ac(self):
        path = self.dbusmock.AddAC("mock_AC", "Mock AC")
        self.assertEqual(path, "/org/freedesktop/UPower/devices/mock_AC")

        self.assertRegex(
            self.p_mock.stdout.read(),
            b"emit /org/freedesktop/UPower org.freedesktop.UPower.DeviceAdded "
            b'"/org/freedesktop/UPower/devices/mock_AC"\n',
        )

        out = subprocess.check_output(["upower", "--dump"], text=True)
        self.assertRegex(out, "Device: " + path)
        # note, Add* is not magic: this just adds an object, not change
        # properties
        self.assertRegex(out, "on-battery:\\s+yes")
        self.assertRegex(out, "lid-is-present:\\s+yes")
        # print('--------- out --------\n%s\n------------' % out)

        with subprocess.Popen(["upower", "--monitor-detail"], stdout=subprocess.PIPE, universal_newlines=True) as mon:
            time.sleep(0.3)
            self.dbusmock.SetDeviceProperties(path, {"PowerSupply": dbus.Boolean(True)})
            time.sleep(0.2)

            mon.terminate()
            out = mon.communicate()[0]
            self.assertRegex(out, "device changed:\\s+" + path)
            # print('--------- monitor out --------\n%s\n------------' % out)

    def test_discharging_battery(self):
        path = self.dbusmock.AddDischargingBattery("mock_BAT", "Mock Battery", 30.0, 1200)
        self.assertEqual(path, "/org/freedesktop/UPower/devices/mock_BAT")

        self.assertRegex(
            self.p_mock.stdout.read(),
            b"emit /org/freedesktop/UPower org.freedesktop.UPower.DeviceAdded "
            b'"/org/freedesktop/UPower/devices/mock_BAT"\n',
        )

        out = subprocess.check_output(["upower", "--dump"], text=True)
        self.assertRegex(out, "Device: " + path)
        # note, Add* is not magic: this just adds an object, not change
        # properties
        self.assertRegex(out, "on-battery:\\s+yes")
        self.assertRegex(out, "lid-is-present:\\s+yes")
        self.assertRegex(out, " present:\\s+yes")
        self.assertRegex(out, " percentage:\\s+30%")
        self.assertRegex(out, " time to empty:\\s+20.0 min")
        self.assertRegex(out, " state:\\s+discharging")

    def test_charging_battery(self):
        path = self.dbusmock.AddChargingBattery("mock_BAT", "Mock Battery", 30.0, 1200)
        self.assertEqual(path, "/org/freedesktop/UPower/devices/mock_BAT")

        self.assertRegex(
            self.p_mock.stdout.read(),
            b"emit /org/freedesktop/UPower org.freedesktop.UPower.DeviceAdded "
            b'"/org/freedesktop/UPower/devices/mock_BAT"\n',
        )

        out = subprocess.check_output(["upower", "--dump"], text=True)
        self.assertRegex(out, "Device: " + path)
        # note, Add* is not magic: this just adds an object, not change
        # properties
        self.assertRegex(out, "on-battery:\\s+yes")
        self.assertRegex(out, "lid-is-present:\\s+yes")
        self.assertRegex(out, " present:\\s+yes")
        self.assertRegex(out, " percentage:\\s+30%")
        self.assertRegex(out, " time to full:\\s+20.0 min")
        self.assertRegex(out, " state:\\s+charging")

    def test_charge_threshold_unsupported(self):
        path = self.dbusmock.AddDischargingBattery("mock_BAT", "Mock Battery", 30.0, 1200)
        device = self.dbus_con.get_object(BUS_NAME, path)

        props = device.GetAll(DEVICE_IFACE)
        self.assertEqual(props["ChargeStartThreshold"], 0)
        self.assertEqual(props["ChargeEndThreshold"], 0)
        self.assertEqual(props["ChargeThresholdEnabled"], False)
        self.assertEqual(props["ChargeThresholdSupported"], False)
        self.assertEqual(props["ChargeThresholdSettingsSupported"], 0)

        with self.assertRaises(dbus.exceptions.DBusException) as cm:
            device.EnableChargeThreshold(True)
        self.assertEqual(cm.exception.get_dbus_name(), "org.freedesktop.UPower.GeneralError")
        self.assertEqual(device.Get(DEVICE_IFACE, "ChargeThresholdEnabled"), False)

    def test_charge_threshold(self):
        path = self.dbusmock.AddChargingBattery("mock_BAT", "Mock Battery", 30.0, 1200)
        self.dbusmock.SetDeviceProperties(
            path,
            {
                "ChargeThresholdSupported": True,
                "ChargeThresholdSettingsSupported": dbus.UInt32(3),
                "ChargeStartThreshold": dbus.UInt32(75),
                "ChargeEndThreshold": dbus.UInt32(80),
            },
        )
        device = self.dbus_con.get_object(BUS_NAME, path)
        # only check the log of the next call
        self.p_mock.stdout.read()

        device.EnableChargeThreshold(True)
        self.assertRegex(
            self.p_mock.stdout.read(),
            b"emit " + path.encode() + b" org.freedesktop.DBus.Properties.PropertiesChanged "
            b'"org.freedesktop.UPower.Device" {"ChargeThresholdEnabled": True}',
        )

        out = subprocess.check_output(["upower", "--show-info", path], text=True)
        self.assertRegex(out, "charge-start-threshold:\\s+75%")
        self.assertRegex(out, "charge-end-threshold:\\s+80%")
        self.assertRegex(out, "charge-threshold-enabled:\\s+yes")
        self.assertRegex(out, "charge-threshold-supported:\\s+yes")

        device.EnableChargeThreshold(False)
        self.assertEqual(device.Get(DEVICE_IFACE, "ChargeThresholdEnabled"), False)

    def test_enumerate(self):
        self.dbusmock.AddAC("mock_AC", "Mock AC")
        self.assertEqual(self.obj_upower.EnumerateDevices(), ["/org/freedesktop/UPower/devices/mock_AC"])

    def test_display_device_default(self):
        path = self.obj_upower.GetDisplayDevice()
        self.assertEqual(path, "/org/freedesktop/UPower/devices/DisplayDevice")
        display_dev = self.dbus_con.get_object(BUS_NAME, path)
        props = display_dev.GetAll(DEVICE_IFACE)

        # http://cgit.freedesktop.org/upower/tree/src/org.freedesktop.UPower.xml
        # defines the properties which are defined
        self.assertEqual(
            set(props.keys()),
            {
                "Type",
                "State",
                "Percentage",
                "Energy",
                "EnergyFull",
                "EnergyRate",
                "TimeToEmpty",
                "TimeToFull",
                "IsPresent",
                "IconName",
                "WarningLevel",
                "ChargeThresholdEnabled",
            },
        )

        # not set up by default, so should not present
        self.assertEqual(props["IsPresent"], False)
        self.assertEqual(props["IconName"], "")
        self.assertEqual(props["WarningLevel"], UP_DEVICE_LEVEL_NONE)

    def test_setup_display_device(self):
        self.dbusmock.SetupDisplayDevice(2, 1, 50.0, 40.0, 80.0, 2.5, 3600, 1800, True, "half-battery", 3)

        path = self.obj_upower.GetDisplayDevice()
        display_dev = self.dbus_con.get_object(BUS_NAME, path)
        props = display_dev.GetAll(DEVICE_IFACE)

        # just some spot-checks, check all the values from upower -d
        self.assertEqual(props["Type"], 2)
        self.assertEqual(props["Percentage"], 50.0)
        self.assertEqual(props["WarningLevel"], 3)

        env = os.environ.copy()
        env["LC_ALL"] = "C"
        try:
            del env["LANGUAGE"]
        except KeyError:
            pass

        out = subprocess.check_output(["upower", "--dump"], text=True, env=env)
        self.assertIn("/DisplayDevice\n", out)
        self.assertIn("  battery\n", out)  # type
        self.assertRegex(out, r"state:\s+charging")
        self.assertRegex(out, r"percentage:\s+50%")
        self.assertRegex(out, r"energy:\s+40 Wh")
        self.assertRegex(out, r"energy-full:\s+80 Wh")
        self.assertRegex(out, r"energy-rate:\s+2.5 W")
        self.assertRegex(out, r"time to empty:\s+1\.0 hours")
        self.assertRegex(out, r"time to full:\s+30\.0 minutes")
        self.assertRegex(out, r"present:\s+yes")
        self.assertRegex(out, r"icon-name:\s+'half-battery'")
        self.assertRegex(out, r"warning-level:\s+low")


if __name__ == "__main__":
    # avoid writing to stderr
    unittest.main(testRunner=unittest.TextTestRunner(stream=sys.stdout))
