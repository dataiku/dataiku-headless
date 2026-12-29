# Copyright 2026 Dataiku SAS
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Session-scoped opt-out from native certificate policy checks."""

import ssl

import requests
import truststore


class _UnverifiedSSLContext(truststore.SSLContext):
    """Use stdlib TLS without truststore's post-handshake verification.

    truststore 0.10.5 still rejects some macOS policy errors with CERT_NONE:
    it only tolerates errSecNotTrusted and errSecCertificateExpired, so other
    Apple policy failures (validity period too long, missing EKU, ...) still
    raise. See
    https://github.com/sethmlarson/truststore/blob/ddb380b919e4589c188e2fbc4f615fed49a37626/src/truststore/_macos.py#L536-L543
    and the related https://github.com/sethmlarson/truststore/issues/274.
    Remove this workaround once truststore skips native policy checks when
    verification is disabled.

    Its private backing context is needed because global SSL injection also
    patches the stdlib context setters. Keep that dependency isolated here;
    never change the process-wide truststore configuration for a request.
    tests/test_tls_trust.py::test_truststore_private_internals_still_exist
    fails if truststore renames the internals used here.
    """

    def __init__(self, protocol):
        super().__init__(protocol)
        self.check_hostname = False
        self.verify_mode = ssl.CERT_NONE
        self._ctx.sslsocket_class = ssl.SSLSocket
        self._ctx.sslobject_class = ssl.SSLObject

    def wrap_socket(self, *args, **kwargs):
        if self.verify_mode != ssl.CERT_NONE or self.check_hostname:
            raise ValueError("This TLS context is only for unverified connections")
        return self._ctx.wrap_socket(*args, **kwargs)

    def wrap_bio(self, *args, **kwargs):
        if self.verify_mode != ssl.CERT_NONE or self.check_hostname:
            raise ValueError("This TLS context is only for unverified connections")
        return self._ctx.wrap_bio(*args, **kwargs)


class _UnverifiedTLSAdapter(requests.adapters.HTTPAdapter):
    def __init__(self):
        self._unverified_context = _UnverifiedSSLContext(ssl.PROTOCOL_TLS_CLIENT)
        super().__init__()

    def build_connection_pool_key_attributes(self, request, verify, cert=None):
        host, pool = super().build_connection_pool_key_attributes(request, verify, cert)
        if verify is False:
            # The request pool parameters also apply to HTTP CONNECT proxies.
            pool["ssl_context"] = self._unverified_context
        return host, pool


def disable_certificate_verification(session: requests.Session) -> None:
    """Disable verification for this Dataiku session, including native checks."""
    session.verify = False
    session.mount("https://", _UnverifiedTLSAdapter())
