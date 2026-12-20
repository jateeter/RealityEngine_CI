# ChirpStack/PostgreSQL secure runtime qualification — V0.0.4

## Verified boundary

[Hosted ARM64 run 50625788482](https://github.com/jateeter/RealityEngine_CI/actions/runs/50625788482), at CI commit `58f5b81beefde3625ee3bd1baeba18fec6e6d483`, passed all 13 checks. The pinned PostgreSQL 17.12 runtime negotiated TLS 1.3 with the expected client certificate identity, preserved committed data and rolled back the separate uncommitted transaction. It rejected wrong client CN, wrong server hostname, revoked certificate, untrusted CA, missing client certificate, plaintext and TLS 1.2. Ownership-checked cleanup verified no fixture containers or network remained.

[Exact results and provenance](postgres-secure-runtime-review.json) persist independently of the hosted artifact's 30-day retention. The [initial failed hosted result](postgres-runtime-initial-hosted-failure.json) is retained: the server correctly rejected an untrusted CA, but the assertion expected a different diagnostic. The full fixture was rerun after correcting that oracle.

This is an isolated ephemeral database component test, not ChirpStack application compatibility, production readiness, persistence/recovery, schema migrations, extension support, vulnerability clearance or domain acceptance. No Mosquitto, Redis or ChirpStack runtime was started by this fixture. Its private CA and certificates never alter installation trust.

## Confirmed ChirpStack boundary

The annotated release tag `v4.20.2`, object `872f9e7a02c37f2fe0a30e50d9b9015e4f0382bf`, resolves to commit `fbdd5bf76b67807670a0240b11bffc7034ac09d5`. Earlier source links used the tag object as a commit; the corrected immutable links below retrieve byte-identical source, matching the earlier recorded hashes.

- [API source](https://github.com/chirpstack/chirpstack/blob/fbdd5bf76b67807670a0240b11bffc7034ac09d5/chirpstack/src/api/mod.rs): `grpc.serve(bind)` with no native TLS setup; SHA256 `252a5442f4d6ea4a7f7e721a1957c192db53cc8becea3b95d0fc869b7e41ae0e`.
- [API configuration](https://github.com/chirpstack/chirpstack/blob/fbdd5bf76b67807670a0240b11bffc7034ac09d5/chirpstack/src/config.rs): Api contains bind and secret, without TLS identity fields; SHA256 `b99defa1850d631b79d83d7b6376eba36005d574e4f66955d2601d211f25f3ce`.
- [PostgreSQL connector](https://github.com/chirpstack/chirpstack/blob/fbdd5bf76b67807670a0240b11bffc7034ac09d5/chirpstack/src/storage/postgres.rs): rustls uses root certificates followed by `with_no_client_auth()`; SHA256 `f403dca318ca1703a42486af3809b67b3c70474f59072728c7544b2c5c72778a`.

Consequently, PostgreSQL component success does not qualify the stock application connector. No plaintext/private-hop exception or non-mTLS exception is inferred. The stock server remains held.

## Remaining engineering steps

1. Provide a conforming native transport build or a reviewed bounded integration architecture. For native work, add API server identity, trusted-client CA and enforced TLS profile; add PostgreSQL client identity/key loading and server-name validation. Secrets must remain outside source/config artifacts, with fail-closed startup on missing or invalid credentials. Do not launch insecure upstream defaults.
2. Run API positive and negative identity/authorization cases against the exact candidate image. Cover missing/wrong/revoked credentials, hostname, protocol floor, unauthorized operations and independently checked responses. TLS identity is distinct from application authorization.
3. Run the actual application PostgreSQL connector against this strict database fixture. Prove server verification and client identity, migrations and required extensions, bounded database privileges, transaction/readback, failed connections and no downgrade/retry to plaintext.
4. Qualify Redis transport and application authentication separately, plus ChirpStack's MQTT client configuration against an acceptable broker candidate. Keep the 16 Mosquitto package findings (7 HIGH) open; the previous MQTT component pass does not clear them.
5. Integrate the application event path with the existing synthetic-source parser; preserve device/gateway identity, timing, epochs and duplicate rejection. Do not infer LoRaWAN radio/join qualification or agentic actuation authority.
6. Add persistent storage and restart/recovery evidence separately before claiming durability. Re-run affected V0.0.4 cases and update EI04–EI24 coverage only with actual evidence.

V0.0.3 remains closed. These results grant no new general acceptance-case pass, organizational certification or domain admission. All remaining work is V0.0.4.
