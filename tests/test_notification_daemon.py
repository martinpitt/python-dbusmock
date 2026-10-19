# SPDX-License-Identifier: LGPL-3.0-or-later

__author__ = "Martin Pitt"
__copyright__ = """
(c) 2012 Canonical Ltd.
(c) 2017 - 2022 Martin Pitt <martin@piware.de>
"""

import fcntl
import os
import subprocess
import sys
import unittest

import dbus
import gi

import dbusmock
from dbusmock.templates.notification_daemon import MAIN_IFACE

try:
    gi.require_version("Notify", "0.7")
    from gi.repository import GLib, Notify  # pylint: disable=no-name-in-module
except ValueError:
    Notify = None

try:
    notify_send_version = subprocess.check_output(["notify-send", "--version"], text=True)
    notify_send_version = notify_send_version.split()[-1]
except (OSError, subprocess.CalledProcessError):
    notify_send_version = ""


@unittest.skipUnless(notify_send_version, "notify-send not installed")
@unittest.skipIf(os.path.exists("/etc/apparmor.d/notify-send"), "AppArmor profile for notify-send active")
class TestNotificationDaemon(dbusmock.DBusTestCase):
    """Test mocking notification-daemon"""

    @classmethod
    def setUpClass(cls):
        cls.start_session_bus()
        cls.dbus_con = cls.get_dbus(False)

    def setUp(self):
        self.p_mock, self.obj_daemon = self.spawn_server_template("notification_daemon", {}, stdout=subprocess.PIPE)
        self.addCleanup(self.p_mock.wait)
        self.addCleanup(self.p_mock.terminate)
        self.addCleanup(self.p_mock.stdout.close)
        # set log to nonblocking
        flags = fcntl.fcntl(self.p_mock.stdout, fcntl.F_GETFL)
        fcntl.fcntl(self.p_mock.stdout, fcntl.F_SETFL, flags | os.O_NONBLOCK)

    def test_no_options(self):
        """notify-send with no options"""

        subprocess.check_call(["notify-send", "title", "my text"])
        log = self.p_mock.stdout.read()
        self.assertRegex(log, b'[0-9.]+ Notify "notify-send" 0 "" "title" "my text" \\[\\]')

    def test_options(self):
        """notify-send with some options"""

        subprocess.check_call(["notify-send", "-t", "27", "-a", "fooApp", "-i", "warning_icon", "title", "my text"])
        log = self.p_mock.stdout.read()
        # HACK: Why is the timeout missing on s390x?
        if os.uname().machine != "s390x":
            self.assertRegex(log, rb"[0-9.]+ Notify.* 27\n")
        # libnotify 0.8.4 changes warning_icon from positional to optional argument, so check that separately
        self.assertRegex(log, rb'[0-9.]+ Notify "fooApp" 0 "(warning_icon)?" "title" "my text" \[\] {.*"urgency": 1')
        self.assertRegex(log, rb"[0-9.]+ Notify .*warning_icon")

    def test_id(self):
        """ID handling"""

        notify_proxy = dbus.Interface(
            self.dbus_con.get_object("org.freedesktop.Notifications", "/org/freedesktop/Notifications"),
            "org.freedesktop.Notifications",
        )

        # with input ID 0 it should generate new IDs
        id_ = notify_proxy.Notify("test", 0, "", "summary", "body", [], {}, -1)
        self.assertEqual(id_, 1)
        id_ = notify_proxy.Notify("test", 0, "", "summary", "body", [], {}, -1)
        self.assertEqual(id_, 2)

        # an existing ID should just be bounced back
        id_ = notify_proxy.Notify("test", 4, "", "summary", "body", [], {}, -1)
        self.assertEqual(id_, 4)
        id_ = notify_proxy.Notify("test", 1, "", "summary", "body", [], {}, -1)
        self.assertEqual(id_, 1)

        # the previous doesn't forget the counter
        id_ = notify_proxy.Notify("test", 0, "", "summary", "body", [], {}, -1)
        self.assertEqual(id_, 3)

    def test_close(self):
        """CloseNotification() and NotificationClosed() signal"""

        notify_proxy = dbus.Interface(
            self.dbus_con.get_object("org.freedesktop.Notifications", "/org/freedesktop/Notifications"),
            "org.freedesktop.Notifications",
        )

        id_ = notify_proxy.Notify("test", 0, "", "summary", "body", [], {}, -1)
        self.assertEqual(id_, 1)

        # known notification, should send a signal
        notify_proxy.CloseNotification(id_)
        log = self.p_mock.stdout.read()
        self.assertRegex(log, b"[0-9.]+ emit .*NotificationClosed 1 1\n")

        # unknown notification, don't send a signal
        notify_proxy.CloseNotification(id_ + 1)
        log = self.p_mock.stdout.read()
        self.assertNotIn(b"NotificationClosed", log)


@unittest.skipUnless(Notify, "Notify GObject introspection data not installed")
class TestNotificationActions(dbusmock.DBusTestCase):
    """Test a libnotify client with notification actions

    This is an example for testing your application's notifications. Unlike
    TestNotificationDaemon, it does not need notify-send. It requires PyGObject and the
    Notify introspection data (``python3-gi`` and ``gir1.2-notify-0.7`` on Debian-based OSes).
    """

    @classmethod
    def setUpClass(cls):
        cls.start_session_bus()

    def setUp(self):
        server = dbusmock.SpawnedMock.spawn_with_template("notification_daemon", {"capabilities": "body actions"})
        self.addCleanup(server.terminate)
        self.mock = dbus.Interface(server.obj, dbusmock.MOCK_IFACE)

    def test_action(self):
        """Inspect a notification and simulate activating its action"""

        # Stand-in for the application under test: create a notification with an action
        Notify.init("Example application")
        self.addCleanup(Notify.uninit)
        notification = Notify.Notification.new("Download complete", "report.pdf")
        invoked_actions = []
        loop = GLib.MainLoop()

        def on_action(_notification, action):
            invoked_actions.append(action)
            loop.quit()

        notification.add_action("default", "Open", on_action)
        notification.show()

        # The mock records the method calls with their arguments
        calls = self.mock.GetMethodCalls("Notify")
        self.assertEqual(len(calls), 1)
        _timestamp, (app_name, _replaces_id, _icon, summary, body, actions, _hints, _timeout) = calls[0]
        self.assertEqual(app_name, "Example application")
        self.assertEqual(summary, "Download complete")
        self.assertEqual(body, "report.pdf")
        self.assertEqual(actions, ["default", "Open"])

        # The mock does not show notifications, so there is nothing to click on. Simulate
        # that with the signal that the notification daemon sends when the user activates
        # an action. The client only receives it when running its main loop.
        self.mock.EmitSignal(MAIN_IFACE, "ActionInvoked", "us", [notification.props.id, "default"])
        timeout = GLib.timeout_add(3000, loop.quit)
        loop.run()
        GLib.source_remove(timeout)
        self.assertEqual(invoked_actions, ["default"])


if __name__ == "__main__":
    # avoid writing to stderr
    unittest.main(testRunner=unittest.TextTestRunner(stream=sys.stdout))
