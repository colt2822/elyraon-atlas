import json
import os
import tempfile
import threading
import unittest
from unittest import mock
from urllib.request import ProxyHandler

from atlas import provider

ENV_KEYS = (
    "ATLAS_PROVIDER",
    "ATLAS_LOCAL_PORT",
    "ATLAS_LOCAL_ENDPOINT",
    "ATLAS_MODEL",
    "ATLAS_MAX_TOKENS",
    "ATLAS_CLOUD_CONFIRM",
    "ATLAS_CLOUD_MAX_REQUESTS",
    "DEEPSEEK_API_KEY",
    "HOME",
)
CHAT = b'{"choices": [{"message": {"content": "ok"}}]}'
SECRET = "sk-test-secret-never-log"


class Response:
    def __init__(self, payload):
        self.payload = payload

    def read(self, amount=-1):
        if amount is None or amount < 0:
            return self.payload
        return self.payload[:amount]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Opener:
    def __init__(self, payload=CHAT, error=None):
        self.payload = payload
        self.error = error
        self.calls = []

    def open(self, request, timeout=None):
        self.calls.append((request, timeout))
        if self.error is not None:
            raise self.error
        return Response(self.payload)


class Base(unittest.TestCase):
    def setUp(self):
        self.saved = {key: os.environ.pop(key, None) for key in ENV_KEYS}
        provider.reset()

    def tearDown(self):
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        provider.reset()

    def setenv(self, **values):
        os.environ.update(values)

    def install(self, payload=CHAT, error=None):
        fake = Opener(payload, error)
        self.handlers = ()

        def factory(*handlers):
            self.handlers = handlers
            return fake

        patcher = mock.patch.object(provider, "build_opener", factory)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    def no_traffic(self):
        def forbidden(*args, **kwargs):
            raise AssertionError("network opener must not be built")

        patcher = mock.patch.object(provider, "build_opener", forbidden)
        patcher.start()
        self.addCleanup(patcher.stop)


class Offline(Base):
    def test_default_is_offline_without_traffic(self):
        self.no_traffic()
        self.assertEqual(provider.preview()["provider"], "offline")
        self.assertFalse(provider.preview()["enabled"])
        with self.assertRaises(provider.ProviderError):
            provider.call("hello")

    def test_unknown_provider_rejected(self):
        self.setenv(ATLAS_PROVIDER="somewhere")
        self.no_traffic()
        with self.assertRaises(provider.ProviderError):
            provider.call("hello")


class Local(Base):
    def test_local_request_is_loopback_and_has_no_key(self):
        fake = self.install()
        self.setenv(ATLAS_PROVIDER="local", DEEPSEEK_API_KEY=SECRET)
        self.assertEqual(provider.call("hello"), "ok")
        self.assertEqual(len(fake.calls), 1)
        request, timeout = fake.calls[0]
        self.assertTrue(request.full_url.startswith("http://127.0.0.1:8138/v1/chat/completions"))
        self.assertIsNone(request.get_header("Authorization"))
        self.assertNotIn(SECRET, str(request.header_items()))
        self.assertNotIn(SECRET, request.full_url)
        self.assertEqual(timeout, provider.TIMEOUT_SECONDS)
        self.assertEqual(json.loads(request.data)["messages"][0]["content"], "hello")

    def test_local_port_and_endpoint_are_configurable(self):
        fake = self.install()
        self.setenv(
            ATLAS_PROVIDER="local",
            ATLAS_LOCAL_ENDPOINT="http://localhost:9123/custom/chat/completions",
        )
        provider.call("hello")
        self.assertEqual(
            fake.calls[0][0].full_url,
            "http://localhost:9123/custom/chat/completions",
        )

        self.setenv(ATLAS_PROVIDER="local", ATLAS_LOCAL_PORT="9124")
        os.environ.pop("ATLAS_LOCAL_ENDPOINT")
        provider.call("hello")
        self.assertEqual(
            fake.calls[1][0].full_url,
            "http://127.0.0.1:9124/v1/chat/completions",
        )

    def test_local_rejects_non_loopback_without_traffic(self):
        for endpoint in (
            "http://example.com/v1/chat/completions",
            "https://api.deepseek.com/chat/completions",
            "http://user:pass@127.0.0.1:8138/v1/chat/completions",
        ):
            self.setenv(ATLAS_PROVIDER="local", ATLAS_LOCAL_ENDPOINT=endpoint)
            self.no_traffic()
            with self.assertRaises(provider.ProviderError):
                provider.call("hello")

    def test_local_models_listing_uses_models_path(self):
        fake = self.install(b'{"data": [{"id": "mini"}, {"id": "tiny"}]}')
        self.setenv(ATLAS_PROVIDER="local", ATLAS_LOCAL_PORT="8138")
        self.assertEqual(provider.call(), ["mini", "tiny"])
        self.assertEqual(
            fake.calls[0][0].full_url, "http://127.0.0.1:8138/v1/models"
        )


class Cloud(Base):
    def cloud_env(self, **extra):
        values = dict(ATLAS_PROVIDER="deepseek", DEEPSEEK_API_KEY=SECRET)
        values.update(extra)
        self.setenv(**values)

    def test_confirmation_required_without_traffic(self):
        self.cloud_env()
        self.no_traffic()
        with self.assertRaises(provider.ProviderError) as caught:
            provider.call("hello")
        self.assertNotIn(SECRET, str(caught.exception))

    def test_explicit_key_required_and_no_file_discovery(self):
        with tempfile.TemporaryDirectory() as home:
            env_dir = os.path.join(home, ".hermes", "profiles", "agent-office")
            os.makedirs(env_dir)
            with open(os.path.join(env_dir, ".env"), "w") as handle:
                handle.write("DEEPSEEK_API_KEY=%s\n" % SECRET)
            self.cloud_env(ATLAS_CLOUD_CONFIRM="1", HOME=home)
            os.environ.pop("DEEPSEEK_API_KEY")
            self.no_traffic()
            with self.assertRaises(provider.ProviderError) as caught:
                provider.call("hello")
            self.assertNotIn(SECRET, str(caught.exception))

    def test_cloud_success_uses_fixed_https_endpoint(self):
        fake = self.install(b'{"choices": [{"message": {"content": "cloud ok"}}]}')
        self.cloud_env(ATLAS_CLOUD_CONFIRM="1")
        self.assertEqual(provider.call("hello"), "cloud ok")
        request, timeout = fake.calls[0]
        self.assertEqual(request.full_url, provider.DEEPSEEK_URL)
        self.assertTrue(request.full_url.startswith("https://"))
        self.assertEqual(request.get_header("Authorization"), "Bearer " + SECRET)
        self.assertEqual(timeout, provider.TIMEOUT_SECONDS)

    def test_budget_is_hard_and_in_process(self):
        fake = self.install()
        self.cloud_env(ATLAS_CLOUD_CONFIRM="1", ATLAS_CLOUD_MAX_REQUESTS="1")
        self.assertEqual(provider.call("one"), "ok")
        with self.assertRaises(provider.ProviderError):
            provider.call("two")
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(provider.cloud_remaining(), 0)

    def test_budget_rejects_invalid_limits(self):
        self.cloud_env(ATLAS_CLOUD_CONFIRM="1", ATLAS_CLOUD_MAX_REQUESTS="0")
        self.no_traffic()
        with self.assertRaises(provider.ProviderError):
            provider.call("hello")

    def test_cancellation_does_not_consume_budget(self):
        self.cloud_env(ATLAS_CLOUD_CONFIRM="1", ATLAS_CLOUD_MAX_REQUESTS="1")
        self.no_traffic()
        stop = threading.Event()
        stop.set()
        with self.assertRaises(provider.ProviderError):
            provider.call("hello", cancel=stop)
        self.assertEqual(provider.cloud_remaining(), 1)


class Limits(Base):
    def test_prompt_bytes_blocked_before_send(self):
        self.setenv(ATLAS_PROVIDER="local")
        self.no_traffic()
        with self.assertRaises(provider.ProviderError):
            provider.call("x" * (provider.MAX_PROMPT_BYTES + 1))

    def test_output_tokens_capped_positive(self):
        self.setenv(ATLAS_PROVIDER="local")
        self.no_traffic()
        self.assertEqual(
            provider.preview("hi", max_tokens=10**9)["max_output_tokens"],
            provider.MAX_OUTPUT_TOKENS,
        )
        with self.assertRaises(provider.ProviderError):
            provider.preview("hi", max_tokens=0)

    def test_request_body_uses_capped_tokens(self):
        fake = self.install()
        self.setenv(ATLAS_PROVIDER="local")
        provider.call("hi", max_tokens=10**9)
        self.assertEqual(
            json.loads(fake.calls[0][0].data)["max_tokens"],
            provider.MAX_OUTPUT_TOKENS,
        )

    def test_oversized_response_rejected(self):
        self.install(b"x" * (provider.MAX_RESPONSE_BYTES + 1))
        self.setenv(ATLAS_PROVIDER="local")
        with self.assertRaises(provider.ProviderError):
            provider.call("hi")

    def test_invalid_response_sanitized(self):
        self.setenv(ATLAS_PROVIDER="local")
        for payload in (b"not json", b'{"choices": []}', b'{"data": 1}'):
            self.install(payload)
            with self.assertRaises(provider.ProviderError) as caught:
                provider.call("hi")
            self.assertNotIn("not json", str(caught.exception))


class Failures(Base):
    def test_timeout_and_network_errors_are_sanitized(self):
        self.setenv(
            ATLAS_PROVIDER="deepseek",
            ATLAS_CLOUD_CONFIRM="1",
            DEEPSEEK_API_KEY=SECRET,
        )
        for error in (
            TimeoutError("timed out " + SECRET),
            OSError("connect failed " + provider.DEEPSEEK_URL + " " + SECRET),
        ):
            self.install(error=error)
            with self.assertRaises(provider.ProviderError) as caught:
                provider.call("hi")
            text = str(caught.exception)
            self.assertNotIn(SECRET, text)
            self.assertNotIn("api.deepseek.com", text)
            self.assertNotIn("timed out", text)

    def test_cancellation_before_send(self):
        self.setenv(ATLAS_PROVIDER="local")
        self.no_traffic()
        with self.assertRaises(provider.ProviderError):
            provider.call("hi", cancel=lambda: True)

    def test_provider_error_stays_oserror_for_research(self):
        self.assertTrue(issubclass(provider.ProviderError, OSError))


class Preview(Base):
    def test_preview_has_no_sensitive_values(self):
        self.setenv(
            ATLAS_PROVIDER="deepseek",
            ATLAS_CLOUD_CONFIRM="1",
            DEEPSEEK_API_KEY=SECRET,
        )
        self.no_traffic()
        info = provider.preview("hello")
        text = json.dumps(info)
        self.assertNotIn(SECRET, text)
        self.assertNotIn("Authorization", text)
        self.assertFalse(info["secrets_included"])
        self.assertTrue(info["cloud_confirmed"])
        self.assertTrue(info["cloud_api_key_present"])
        self.assertEqual(info["endpoint"], provider.DEEPSEEK_URL)
        self.assertEqual(info["prompt_bytes"], 5)
        self.assertGreater(info["cloud_requests_limit"], 0)


class Transport(Base):
    def test_no_redirects_and_no_proxies(self):
        self.install()
        self.setenv(ATLAS_PROVIDER="local")
        provider.call("hi")
        redirects = [h for h in self.handlers if isinstance(h, provider.NoRedirect)]
        proxies = [h for h in self.handlers if isinstance(h, ProxyHandler)]
        self.assertEqual(len(redirects), 1)
        self.assertEqual(len(proxies), 1)
        self.assertEqual(proxies[0].proxies, {})


if __name__ == "__main__":
    unittest.main()
