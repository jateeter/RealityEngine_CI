#!/usr/bin/env python3
"""Apply exact-source native secure transport integration; refuse source drift."""
from pathlib import Path
import argparse,hashlib,shutil
p=argparse.ArgumentParser();p.add_argument('source',type=Path);a=p.parse_args();root=a.source
expected={'chirpstack/src/api/mod.rs':'252a5442f4d6ea4a7f7e721a1957c192db53cc8becea3b95d0fc869b7e41ae0e','chirpstack/src/storage/postgres.rs':'f403dca318ca1703a42486af3809b67b3c70474f59072728c7544b2c5c72778a'}
expected.update({'chirpstack/src/main.rs': 'cdcfdba1cfc0a5799dfafcabf896977fcd609b9e8a594e7c3772d44885c4adbe', 'chirpstack/src/storage/mod.rs': 'e38df64e825be752815af6a5c520280d39af4c37aaf0db691ac76b101614e82d', 'chirpstack/Cargo.toml': '0bff8e047bf106c364d684a6ca03628bc178293e7d726bfe649e8f9ea0e22c1b', 'Cargo.lock': '9cb7588e41a6e53ed8cc3a41293d49bf3920e6aa47849603f03385c0bb6fcc27'})
for name,digest in expected.items():
    if hashlib.sha256((root/name).read_bytes()).hexdigest()!=digest:raise ValueError('Upstream source drift: '+name)
p=root/'chirpstack/src/api/mod.rs';s=p.read_text().replace('pub async fn setup() -> Result<()> {','pub async fn setup() -> Result<()> { setup_with_auxiliary(true).await }\npub async fn setup_secure_transport_only() -> Result<()> { setup_with_auxiliary(false).await }\nasync fn setup_with_auxiliary(auxiliary: bool) -> Result<()> {',1)
s=s.replace('    let backend_handle = tokio::spawn(backend::setup());','    let incoming = crate::energy_secure::api_incoming(bind).await?;\n    if auxiliary {\n    let backend_handle = tokio::spawn(backend::setup());').replace('grpc.serve(bind)','grpc.serve_with_incoming(incoming)').replace('    Ok(())\n}\n\nasync fn service_static_handler', '    } else {\n        tokio::spawn(async move { if let Err(e) = grpc.serve_with_incoming(incoming).await { error!(error = %e, "Secure API error"); std::process::exit(1); } });\n    }\n    Ok(())\n}\n\nasync fn service_static_handler',1);p.write_text(s)
p=root/'chirpstack/src/api/mod.rs';s=p.read_text()
s=s.replace('async fn setup_with_auxiliary(auxiliary: bool) -> Result<()> {','async fn setup_with_auxiliary(auxiliary: bool) -> Result<()> {\n    crate::energy_outbox::prepare(auxiliary).await?;',1)
s=s.replace('.route("/auth/oidc/login", get(oidc::login_handler))','.route("/energy/audit/receipts/{id}", get(crate::energy_outbox::receipt))\n        .route("/energy/audit/operations/{id}", get(crate::energy_governance::operation))\n        .route("/energy/audit/receipts/{id}/operational-publication", axum::routing::post(crate::energy_publication::publish))\n        .route("/energy/audit/receipts/{id}/assessment", axum::routing::post(crate::energy_governance::assess))\n        .route("/energy/audit/receipts/{id}/reconcile", axum::routing::post(crate::energy_governance::reconcile))\n        .route("/auth/oidc/login", get(oidc::login_handler))',1)
s=s.replace('.layer(ApiLoggerLayer {})','.layer(ApiLoggerLayer {})\n        .layer(crate::energy_outbox::AuditLayer)',1)
start=s.index('                    task::spawn(async move {',s.index('// Log API request to Redis'))
end=s.index('                    });',start)+len('                    });')
s=s[:start]+'                    if !crate::energy_outbox::enabled() {\n'+s[start:end]+'\n                    }'+s[end:]
p.write_text(s)
p=root/'chirpstack/src/storage/postgres.rs';s=p.read_text();start=s.index('        let root_certs =');end=s.index('        tokio::spawn(async move {',start)
s=s[:start]+'''        let parsed: tokio_postgres::Config = config.parse().map_err(|e: tokio_postgres::Error| ConnectionError::BadConnection(e.to_string()))?;
        if parsed.get_ssl_mode() != tokio_postgres::config::SslMode::Require {
            return Err(ConnectionError::BadConnection("TLS sslmode=require mandatory; no fallback".into()));
        }
        let rustls_config = crate::energy_secure::postgres_tls(&conf.postgresql.ca_cert)
            .map_err(|e| ConnectionError::BadConnection(e.to_string()))?;
        let tls = tokio_postgres_rustls::MakeRustlsConnect::new(rustls_config);
        let (client, conn) = parsed.connect(tls).await
            .map_err(|e| ConnectionError::BadConnection(e.to_string()))?;
'''+s[end:];p.write_text(s)
p=root/'chirpstack/src/storage/mod.rs';s=p.read_text();assert 'mod postgres;' in s;p.write_text(s.replace('mod postgres;','pub(crate) mod postgres;',1))
p=root/'chirpstack/src/storage/mod.rs';s=p.read_text()
s=s.replace('pub enum AsyncRedisPoolConnection {','pub enum AsyncRedisPoolConnection {\n    SecureClient(redis::aio::MultiplexedConnection),',1)
s=s.replace('AsyncRedisPoolConnection::Client(v) => v.req_packed_command(cmd),','AsyncRedisPoolConnection::SecureClient(v) => v.req_packed_command(cmd),\n            AsyncRedisPoolConnection::Client(v) => v.req_packed_command(cmd),')
s=s.replace('AsyncRedisPoolConnection::Client(v) => v.req_packed_commands(cmd, offset, count),','AsyncRedisPoolConnection::SecureClient(v) => v.req_packed_commands(cmd, offset, count),\n            AsyncRedisPoolConnection::Client(v) => v.req_packed_commands(cmd, offset, count),')
s=s.replace('AsyncRedisPoolConnection::Client(v) => v.get_db(),','AsyncRedisPoolConnection::SecureClient(v) => v.get_db(),\n            AsyncRedisPoolConnection::Client(v) => v.get_db(),')
start=s.index('    if conf.redis.cluster {');end=s.index('    if !conf.redis.key_prefix.is_empty()',start)
s=s[:start]+'    if crate::energy_outbox::enabled() { crate::energy_secure::validate_redis_configuration()?; } else { let _verified_redis = crate::energy_secure::redis_connect().await?; }\n\n'+s[end:]
start=s.index('    let pool = get_async_redis_pool().await?;',s.index('pub async fn get_async_redis_conn'))
end=s.index('\npub async fn run_db_migrations()',start)
s=s[:start]+'    Ok(AsyncRedisPoolConnection::SecureClient(crate::energy_secure::redis_connect().await?))\n}\n'+s[end:]
s=s.replace('    .await?;\n\n    #[cfg(feature = "sqlite")]', '    .await??;\n\n    #[cfg(feature = "sqlite")]')
p.write_text(s)
p=root/'chirpstack/src/main.rs';s=p.read_text().replace('mod adr;','mod energy_governance;\nmod energy_publication;\nmod energy_outbox;\nmod energy_secure;\nmod adr;',1).replace('enum Commands {','enum Commands {\n    /// Bounded qualification using the production API/connector transport. No radio/Redis/MQTT startup.\n    EnergyGovernanceImport { #[arg(long)] file: String },\n    EnergyAuditDrain {},\n    EnergyTransportCheck { #[arg(long)] database: bool, #[arg(long)] application: bool },',1).replace('    match &cli.command {','    match &cli.command {\n        Some(Commands::EnergyGovernanceImport { file }) => energy_governance::import(file).await?,\n        Some(Commands::EnergyAuditDrain {}) => { let n=energy_outbox::drain().await?; println!("EI_AUDIT_DRAINED {}",n); },\n        Some(Commands::EnergyTransportCheck { database, application }) => energy_secure::qualify(*database,*application).await?,',1);p.write_text(s)
p=root/'chirpstack/Cargo.toml';s=p.read_text().replace('[dependencies]','[dependencies]\n  tokio-rustls = { version = "=0.26.6", default-features = false, features = ["ring"] }',1);p.write_text(s)
p=root/'Cargo.lock';s=p.read_text();start=s.index('name = "chirpstack"');end=s.index('\n[[package]]',start);chunk=s[start:end];assert ' "tokio-rustls",' not in chunk;chunk=chunk.replace(' "tokio",',' "tokio",\n "tokio-rustls",');p.write_text(s[:start]+chunk+s[end:])
shutil.copyfile(Path(__file__).with_name('energy_secure.rs'),root/'chirpstack/src/energy_secure.rs')
for name in ('energy_outbox.rs','energy_outbox_schema.sql','energy_governance.rs','energy_publication.rs'):shutil.copyfile(Path(__file__).with_name(name),root/'chirpstack/src'/name)
# Deliberate API-only build has no UI; it does not deliver the upstream web UI.
(root/'ui/build').mkdir(parents=True,exist_ok=True)
(root/'ui/build/index.html').write_text('RealityEngine secure API qualification candidate; no UI delivery.\n')
