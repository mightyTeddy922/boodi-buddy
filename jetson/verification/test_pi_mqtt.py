import os
import unittest
from unittest.mock import Mock, patch

from simulator.jetson.mqtt_output import MqttOutput

PI = "192.168.137.201"


class PiMqttTests(unittest.TestCase):
    @patch("simulator.jetson.mqtt_output.mqtt.Client")
    def test_development_pi_does_not_use_credentials(self, client: Mock) -> None:
        password = Mock()
        with patch.dict(os.environ, APP_ENV="development", PI_DEMO_MQTT_HOST=PI):
            publisher = MqttOutput(password, {}, Mock(), host=PI)
        password.read_text.assert_not_called()
        client.return_value.username_pw_set.assert_not_called()
        client.return_value.connect_async.assert_called_once_with(PI, 1883, 30)
        publisher.close()

    @patch("simulator.jetson.mqtt_output.mqtt.Client")
    def test_reject_wrong_host_and_production(self, client: Mock) -> None:
        for env, host, target in (("production", PI, PI), ("development", PI, "mosquitto"),
                                  ("development", "203.0.113.1", "203.0.113.1")):
            with self.subTest(env=env, host=host), patch.dict(os.environ, APP_ENV=env, PI_DEMO_MQTT_HOST=host):
                with self.assertRaises(ValueError):
                    MqttOutput(Mock(), {}, Mock(), host=target)
        client.return_value.connect_async.assert_not_called()

    @patch("simulator.jetson.mqtt_output.mqtt.Client")
    def test_normal_broker_still_authenticates(self, client: Mock) -> None:
        password = Mock()
        password.read_text.return_value = "test-only\n"
        with patch.dict(os.environ, {}, clear=True):
            publisher = MqttOutput(password, {}, Mock())
        client.return_value.username_pw_set.assert_called_once_with("boodi_jetson", "test-only")
        client.return_value.connect_async.assert_called_once_with("mosquitto", 1883, 30)
        publisher.close()
