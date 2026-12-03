==========================
Post-Quantum Cryptography
==========================

Atmosphere protects external and internal traffic against harvest-now-decrypt-later
attacks using hybrid post-quantum key exchange and quantum-resistant symmetric
wire encryption, while centralizing certificate key configuration for future
post-quantum signature adoption.

****************************
Confidentiality (Key Exchange)
****************************

* **Public edge ingress:** Envoy Gateway ``v1.10.0`` (Envoy Proxy ``v1.40``)
  negotiates ``X25519MLKEM768`` (RFC 10024 / FIPS 203) by default on TLS 1.3
  listeners while preserving classical ``X25519`` fallback for legacy clients.
* **Kubernetes control plane & etcd:** Kubernetes ``1.34.9`` (Go 1.24+) and
  ``etcd`` ``3.6.5`` (Go 1.24.6+) enforce TLS 1.3 and negotiate
  ``X25519MLKEM768`` automatically.
* **East-west cluster traffic:** Cilium ``v1.17.18`` transparent IPsec uses
  per-tunnel derived symmetric AES-256-GCM keys, and Ceph ``msgr2`` runs in
  ``secure`` mode (symmetric AES-GCM authenticated via CephX).
* **Messaging, caching, and SDN:** RabbitMQ ``4.4.1`` (Erlang/OTP 29 +
  OpenSSL 3.5.9) serves AMQPS on port ``5671``, Valkey ``9.2.1`` (Debian 13 /
  OpenSSL 3.5) enforces TLS 1.3 mTLS for Octavia, and OVN OVSDB Northbound and
  Southbound use mTLS over Debian 13 OpenSSL 3.5.
* **OpenStack service containers:** All OpenStack 2026.1+ images run on Debian
  13 (OpenSSL 3.5) with Python 3.13.

**************************************
Certificate Key Agility & ML-DSA Notes
**************************************

All Atmosphere-managed ``cert-manager`` ``Certificate`` resources inherit
``atmosphere_certificate_private_key_algorithm`` (default ``ECDSA``) and
``atmosphere_certificate_private_key_size`` (default ``256``).

When migrating private PKI to ``MLDSA`` (``cert-manager`` ``v1.22+`` with Go
1.27+ consumers), note that Go 1.27 and ``pyca/cryptography`` require RFC 9881
seed-only PKCS#8 ML-DSA private keys, whereas OpenSSL 3.5 writes the ``both``
format by default.

************
Verification
************

Verify hybrid TLS 1.3 key exchange and classical fallback with OpenSSL 3.5+:

.. code-block:: console

   openssl s_client -connect <host>:443 -servername <host> -brief </dev/null
   openssl s_client -connect <host>:443 -servername <host> -groups X25519 -brief </dev/null

Verify hybrid SSH key exchange on OpenSSH 10+:

.. code-block:: console

   ssh -vv -o BatchMode=yes <host> true 2>&1 | grep "kex: algorithm:"
