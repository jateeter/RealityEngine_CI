//! RealityEngine V0.0.4 native transport integration. No insecure fallback.
use anyhow::{Context as _, Result, bail};
use futures::Stream;
use rustls::pki_types::{CertificateDer, CertificateRevocationListDer, PrivateKeyDer};
use sha2::{Digest, Sha256};
use std::{
    fs,
    io::{self, BufReader},
    pin::Pin,
    sync::Arc,
    task::{Context, Poll},
    time::Duration,
};
use tokio::{
    io::{AsyncRead, AsyncWrite, ReadBuf},
    net::{TcpListener, TcpStream},
};
use tokio_rustls::{TlsAcceptor, server::TlsStream};

fn path(name: &str) -> Result<String> {
    let s = std::env::var(name).with_context(|| format!("Required credential path: {name}"))?;
    if s.is_empty() {
        bail!("Empty credential path: {name}")
    }
    Ok(s)
}
fn certs(p: &str) -> Result<Vec<CertificateDer<'static>>> {
    let v = rustls_pemfile::certs(&mut BufReader::new(fs::File::open(p)?))
        .collect::<std::result::Result<Vec<_>, _>>()?;
    if v.is_empty() {
        bail!("Empty certificate chain")
    }
    Ok(v)
}
fn key(p: &str) -> Result<PrivateKeyDer<'static>> {
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let metadata = fs::metadata(p)?;
        if !metadata.is_file() || metadata.permissions().mode() & 0o077 != 0 {
            bail!("Owner-private regular key file required");
        }
    }

    rustls_pemfile::private_key(&mut BufReader::new(fs::File::open(p)?))?
        .context("Missing private key")
}
fn crls(p: &str) -> Result<Vec<CertificateRevocationListDer<'static>>> {
    let v = rustls_pemfile::crls(&mut BufReader::new(fs::File::open(p)?))
        .collect::<std::result::Result<Vec<_>, _>>()?;
    if v.is_empty() {
        bail!("Empty revocation list")
    }
    Ok(v)
}
fn roots(p: &str) -> Result<rustls::RootCertStore> {
    let mut r = rustls::RootCertStore::empty();
    for c in certs(p)? {
        r.add(c)?;
    }
    Ok(r)
}
fn provider() -> Arc<rustls::crypto::CryptoProvider> {
    let mut p = rustls::crypto::ring::default_provider();
    p.cipher_suites = vec![
        rustls::crypto::ring::cipher_suite::TLS13_AES_256_GCM_SHA384,
        rustls::crypto::ring::cipher_suite::TLS13_CHACHA20_POLY1305_SHA256,
    ];
    p.kx_groups = vec![
        rustls::crypto::ring::kx_group::X25519,
        rustls::crypto::ring::kx_group::SECP384R1,
    ];
    Arc::new(p)
}

pub fn postgres_tls(ca: &str) -> Result<rustls::ClientConfig> {
    client_tls(ca, "EI_CHIRPSTACK_PG")
}
fn client_tls(ca: &str, prefix: &str) -> Result<rustls::ClientConfig> {
    if ca.is_empty() {
        bail!("PostgreSQL CA required")
    }
    let p = provider();
    let verifier = rustls::client::WebPkiServerVerifier::builder_with_provider(
        Arc::new(roots(ca)?),
        p.clone(),
    )
    .with_crls(crls(&path(&format!("{prefix}_CRL"))?)?)
    .build()?;
    Ok(rustls::ClientConfig::builder_with_provider(p)
        .with_protocol_versions(&[&rustls::version::TLS13])?
        .with_webpki_verifier(verifier)
        .with_client_auth_cert(
            certs(&path(&format!("{prefix}_CERT"))?)?,
            key(&path(&format!("{prefix}_KEY"))?)?,
        )?)
}

pub struct VerifiedIo(TlsStream<TcpStream>);
impl chirpstack_api::tonic::transport::server::Connected for VerifiedIo {
    type ConnectInfo = ();
    fn connect_info(&self) {}
}
impl AsyncRead for VerifiedIo {
    fn poll_read(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        b: &mut ReadBuf<'_>,
    ) -> Poll<io::Result<()>> {
        Pin::new(&mut self.0).poll_read(cx, b)
    }
}
impl AsyncWrite for VerifiedIo {
    fn poll_write(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        b: &[u8],
    ) -> Poll<io::Result<usize>> {
        Pin::new(&mut self.0).poll_write(cx, b)
    }
    fn poll_flush(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.0).poll_flush(cx)
    }
    fn poll_shutdown(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.0).poll_shutdown(cx)
    }
}
pub async fn api_incoming(
    bind: std::net::SocketAddr,
) -> Result<impl Stream<Item = Result<VerifiedIo, io::Error>> + Send + 'static> {
    let conf = crate::config::get();
    if conf.api.secret.len() < 32 || conf.api.secret == "you-must-replace-this" {
        bail!("Strong API secret required")
    }
    let pin = path("EI_CHIRPSTACK_API_CLIENT_SHA256")?;
    if pin.len() != 64 || !pin.bytes().all(|b| b.is_ascii_hexdigit()) {
        bail!("Exact client certificate SHA256 required")
    }
    let p = provider();
    let verifier = rustls::server::WebPkiClientVerifier::builder_with_provider(
        Arc::new(roots(&path("EI_CHIRPSTACK_API_CA")?)?),
        p.clone(),
    )
    .with_crls(crls(&path("EI_CHIRPSTACK_API_CRL")?)?)
    .build()?;
    let mut c = rustls::ServerConfig::builder_with_provider(p)
        .with_protocol_versions(&[&rustls::version::TLS13])?
        .with_client_cert_verifier(verifier)
        .with_single_cert(
            certs(&path("EI_CHIRPSTACK_API_CERT")?)?,
            key(&path("EI_CHIRPSTACK_API_KEY")?)?,
        )?;
    c.alpn_protocols = vec![b"h2".to_vec(), b"http/1.1".to_vec()];
    let acceptor = TlsAcceptor::from(Arc::new(c));
    let listener = TcpListener::bind(bind).await?;
    Ok(futures::stream::unfold(
        (listener, acceptor, pin.to_lowercase()),
        |(listener, acceptor, pin)| async move {
            loop {
                let (socket, _) = match listener.accept().await {
                    Ok(v) => v,
                    Err(e) => return Some((Err(e), (listener, acceptor, pin))),
                };
                match tokio::time::timeout(Duration::from_secs(5), acceptor.accept(socket)).await {
                    Ok(Ok(tls)) => {
                        let allowed = tls
                            .get_ref()
                            .1
                            .peer_certificates()
                            .and_then(|v| v.first())
                            .map(|c| hex::encode(Sha256::digest(c.as_ref())) == pin)
                            .unwrap_or(false);
                        if allowed {
                            tracing::info!(protocol = ?tls.get_ref().1.protocol_version(), cipher = ?tls.get_ref().1.negotiated_cipher_suite().map(|v| v.suite()), "API mutual TLS accepted");
                            return Some((Ok(VerifiedIo(tls)), (listener, acceptor, pin)));
                        }
                        tracing::warn!("API client identity not authorized");
                    }
                    _ => tracing::warn!("API TLS authentication refused"),
                }
            }
        },
    ))
}

#[derive(diesel::QueryableByName)]
struct Observation {
    #[diesel(sql_type=diesel::sql_types::Text)]
    evidence: String,
}
pub async fn qualify(database: bool, application: bool) -> Result<()> {
    if application {
        crate::storage::setup().await?;
        println!("EI_MIGRATIONS_REDIS_READY");
    }
    if database {
        use diesel_async::{RunQueryDsl, SimpleAsyncConnection};
        let conf = crate::config::get();
        crate::storage::postgres::setup(&conf.postgresql)?;
        let mut conn = crate::storage::postgres::get_async_db_conn().await?;
        conn.batch_execute("CREATE TEMP TABLE ei_transport_probe(id integer primary key); INSERT INTO ei_transport_probe VALUES(1);").await?;
        conn.batch_execute("BEGIN; INSERT INTO ei_transport_probe VALUES(2); ROLLBACK;")
            .await?;
        let v:Observation=diesel::sql_query("SELECT (SELECT count(*) FROM ei_transport_probe)::text || '|' || version || '|' || cipher || '|' || client_dn AS evidence FROM pg_stat_ssl WHERE pid=pg_backend_pid() AND ssl").get_result(&mut *conn).await?;
        if !v.evidence.starts_with("1|TLSv1.3|")
            || !v.evidence.ends_with("/CN=probe/O=RealityEngine")
        {
            bail!("Database transport/readback mismatch")
        }
        println!("EI_POSTGRES_CONNECTOR_PASS {}", v.evidence);
        return Ok(());
    }
    crate::api::setup_secure_transport_only().await?;
    println!("EI_SECURE_API_READY");
    futures::future::pending::<()>().await;
    Ok(())
}

/// Native Redis connection: no downgrade, cluster/sentinel fallback or automatic retry.
pub fn validate_redis_configuration() -> Result<()> {
    let conf = crate::config::get();
    if conf.redis.cluster || !conf.redis.master_name.is_empty() || conf.redis.servers.len() != 1 {
        bail!("Single secure Redis endpoint required")
    }
    let url = url::Url::parse(&conf.redis.servers[0])?;
    if url.scheme() != "rediss"
        || url.fragment().is_some()
        || url.query().is_some()
        || !url.username().is_empty()
        || url.password().is_some()
        || url.path() != "/0"
    {
        bail!("Strict rediss endpoint /0 required; credentials supplied separately")
    }
    let host = url
        .host_str()
        .context("Redis hostname required")?
        .to_owned();
    let ca = path("EI_CHIRPSTACK_REDIS_CA")?;
    let tls = client_tls(&ca, "EI_CHIRPSTACK_REDIS")?;
    let password = fs::read_to_string(path("EI_CHIRPSTACK_REDIS_PASSWORD_FILE")?)?;
    if password.trim().len() < 32 {
        bail!("Redis credential required")
    }
    let _ = (host, tls);
    Ok(())
}
pub async fn redis_connect() -> Result<redis::aio::MultiplexedConnection> {
    validate_redis_configuration()?;
    let conf = crate::config::get();
    if conf.redis.cluster || !conf.redis.master_name.is_empty() || conf.redis.servers.len() != 1 {
        bail!("Single secure Redis endpoint required")
    }
    let url = url::Url::parse(&conf.redis.servers[0])?;
    if url.scheme() != "rediss"
        || url.fragment().is_some()
        || url.query().is_some()
        || !url.username().is_empty()
        || url.password().is_some()
        || url.path() != "/0"
    {
        bail!("Strict rediss endpoint /0 required; credentials supplied separately")
    }
    let host = url
        .host_str()
        .context("Redis hostname required")?
        .to_owned();
    let ca = path("EI_CHIRPSTACK_REDIS_CA")?;
    let tls = client_tls(&ca, "EI_CHIRPSTACK_REDIS")?;
    let socket = tokio::time::timeout(
        Duration::from_secs(5),
        TcpStream::connect((host.as_str(), url.port().unwrap_or(6379))),
    )
    .await??;
    let stream = tokio::time::timeout(
        Duration::from_secs(5),
        tokio_rustls::TlsConnector::from(Arc::new(tls))
            .connect(rustls::pki_types::ServerName::try_from(host)?, socket),
    )
    .await??;
    tracing::info!(protocol=?stream.get_ref().1.protocol_version(),cipher=?stream.get_ref().1.negotiated_cipher_suite().map(|v|v.suite()),"Redis mutual TLS connected");
    let password = fs::read_to_string(path("EI_CHIRPSTACK_REDIS_PASSWORD_FILE")?)?;
    if password.trim().len() < 32 {
        bail!("Redis credential required")
    }
    let info = redis::RedisConnectionInfo::default()
        .set_username("app")
        .set_password(password.trim());
    let (conn, driver) = redis::aio::MultiplexedConnection::new_with_config(
        &info,
        stream,
        redis::AsyncConnectionConfig::default(),
    )
    .await?;
    tokio::spawn(driver);
    Ok(conn)
}
