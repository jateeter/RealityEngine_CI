//! Durable audit metadata only: never replay API operations or infer distributed atomicity.
use anyhow::{Context as _, Result, bail};
use futures::future::BoxFuture;
use prost::Message;
use sha2::{Digest, Sha256};
use std::{sync::Arc, time::Duration};
use tower::{Layer, Service};
use uuid::Uuid;

type Error = Box<dyn std::error::Error + Send + Sync>;
pub fn enabled() -> bool {
    std::env::var("EI_CHIRPSTACK_AUDIT_OUTBOX").as_deref() == Ok("required")
}
fn scope() -> Result<String> {
    let s = crate::config::get().redis.key_prefix.clone();
    if s.is_empty() || s.len() > 128 {
        bail!("Nonempty bounded audit namespace required")
    }
    Ok(s)
}
fn identity() -> Result<String> {
    std::env::var("EI_CHIRPSTACK_API_CLIENT_SHA256").context("Assigned audit identity required")
}
pub async fn db() -> Result<tokio_postgres::Client> {
    let conf = crate::config::get();
    let parsed: tokio_postgres::Config = conf.postgresql.dsn.parse()?;
    if parsed.get_ssl_mode() != tokio_postgres::config::SslMode::Require {
        bail!("Audit database TLS required")
    }
    let tls = tokio_postgres_rustls::MakeRustlsConnect::new(crate::energy_secure::postgres_tls(
        &conf.postgresql.ca_cert,
    )?);
    let (client, connection) =
        tokio::time::timeout(Duration::from_secs(5), parsed.connect(tls)).await??;
    tokio::spawn(async move {
        if let Err(e) = connection.await {
            tracing::warn!(error=%e,"Audit database connection ended")
        }
    });
    Ok(client)
}
pub async fn prepare(production: bool) -> Result<()> {
    if let Ok(v) = std::env::var("EI_CHIRPSTACK_AUDIT_OUTBOX") {
        if v != "required" {
            bail!("Invalid audit mode")
        }
    }
    if production && !enabled() {
        bail!("Durable audit required for normal service startup")
    }
    if !enabled() {
        return Ok(());
    }
    scope()?;
    identity()?;
    crate::energy_governance::prepare(production)?;
    crate::energy_secure::validate_redis_configuration()?;
    if production && std::env::var("EI_CHIRPSTACK_AUDIT_FAULT").is_ok() {
        bail!("Qualification faults forbidden in normal startup")
    }
    db().await?
        .batch_execute(include_str!("energy_outbox_schema.sql"))
        .await?;
    if std::env::var("EI_CHIRPSTACK_AUDIT_DISPATCH").as_deref() == Ok("manual") {
        if production || std::env::var("EI_CHIRPSTACK_QUALIFICATION").as_deref() != Ok("isolated") {
            bail!("Manual dispatch only in isolated qualification")
        }
    } else {
        tokio::spawn(async {
            loop {
                if let Err(e) = drain().await {
                    tracing::warn!(error=%e,"Audit delivery pending; no API replay")
                };
                tokio::time::sleep(Duration::from_millis(250)).await;
            }
        });
    }
    Ok(())
}
pub(crate) async fn fault(point: &str) {
    if std::env::var("EI_CHIRPSTACK_QUALIFICATION").as_deref() == Ok("isolated")
        && std::env::var("EI_CHIRPSTACK_AUDIT_FAULT").as_deref() == Ok(point)
    {
        if let Ok(dir) = std::env::var("EI_CHIRPSTACK_AUDIT_FAULT_DIR") {
            let _ = std::fs::write(std::path::Path::new(&dir).join(point), b"BARRIER_REACHED");
        }
        futures::future::pending::<()>().await;
    }
}
fn payload(
    id: &str,
    service: &str,
    method: &str,
    phase: &str,
    headers: Option<&http::HeaderMap>,
) -> Result<Vec<u8>> {
    let mut metadata = std::collections::HashMap::new();
    metadata.insert("audit_receipt".to_string(), id.to_string());
    metadata.insert("audit_phase".to_string(), phase.to_string());
    if let Some(headers) = headers {
        metadata.insert(
            "response_scope".into(),
            "HEADERS_OBSERVED_NOT_STREAM_COMPLETION".into(),
        );
        metadata.insert(
            "grpc_header_status".into(),
            headers
                .get("grpc-status")
                .map(|v| v.to_str())
                .transpose()?
                .unwrap_or("UNSPECIFIED")
                .into(),
        );
    }
    let data = chirpstack_api::stream::ApiRequestLog {
        service: service.into(),
        method: method.into(),
        metadata,
    }
    .encode_to_vec();
    if data.len() > 65536 {
        bail!("Audit payload exceeds bound")
    }
    Ok(data)
}
async fn event(
    tx: &tokio_postgres::Transaction<'_>,
    id: &str,
    phase: &str,
    data: &Vec<u8>,
) -> Result<()> {
    let operation: Option<String> = tx
        .query_one(
            "SELECT operation_id FROM ei_audit_receipts WHERE id=$1::text::uuid",
            &[&id],
        )
        .await?
        .get(0);
    let mut encoded = data.clone();
    if let Some(op) = operation {
        let mut record = chirpstack_api::stream::ApiRequestLog::decode(data.as_slice())?;
        record.metadata.insert("governed_operation_id".into(), op);
        encoded = record.encode_to_vec();
    }
    let data = &encoded;
    let hash = hex::encode(Sha256::digest(data));
    tx.execute("INSERT INTO ei_audit_outbox(receipt,phase,payload,payload_sha) VALUES($1::text::uuid,$2,$3,$4)",&[&id,&phase,&data,&hash]).await?;
    Ok(())
}
async fn intent(service: &str, method: &str, request_headers: &http::HeaderMap) -> Result<String> {
    if service.len() > 256 || method.len() > 256 {
        bail!("Audit route exceeds bound")
    }
    let id = Uuid::new_v4().to_string();
    let scope = scope()?;
    let who = identity()?;
    let mut client = db().await?;
    let tx = client.transaction().await?;
    tx.query_one(
        "SELECT pg_advisory_xact_lock(hashtextextended($1,0))",
        &[&scope],
    )
    .await?;
    let pending:i64=tx.query_one("SELECT count(*) FROM ei_audit_receipts r WHERE scope=$1 AND (state='INTENT' OR EXISTS(SELECT 1 FROM ei_audit_outbox e WHERE e.receipt=r.id AND delivered_id IS NULL))",&[&scope]).await?.get(0);
    if pending >= 10000 {
        bail!("Audit backlog full; API operation not admitted")
    }
    tx.execute("INSERT INTO ei_audit_receipts(id,scope,identity_sha,service,method,state) VALUES($1::text::uuid,$2,$3,$4,$5,'INTENT')",&[&id,&scope,&who,&service,&method]).await?;
    crate::energy_governance::reserve(&tx, request_headers, &id, service, method).await?;
    event(
        &tx,
        &id,
        "INTENT",
        &payload(&id, service, method, "INTENT", None)?,
    )
    .await?;
    fault("before-intent-commit").await;
    tx.commit().await?;
    fault("after-intent-commit").await;
    Ok(id)
}
async fn headers(id: &str, service: &str, method: &str, headers: &http::HeaderMap) -> Result<()> {
    let mut client = db().await?;
    let tx = client.transaction().await?;
    let namespace = scope()?;
    tx.query_one(
        "SELECT pg_advisory_xact_lock(hashtextextended($1,0))",
        &[&namespace],
    )
    .await?;
    let n=tx.execute("UPDATE ei_audit_receipts SET state='RESPONSE_HEADERS' WHERE id=$1::text::uuid AND state='INTENT'",&[&id]).await?;
    if n != 1 {
        bail!("Invalid audit receipt transition")
    }
    event(
        &tx,
        id,
        "RESPONSE_HEADERS",
        &payload(id, service, method, "RESPONSE_HEADERS", Some(headers))?,
    )
    .await?;
    tx.commit().await?;
    fault("after-headers-commit").await;
    Ok(())
}

#[derive(Clone, Debug)]
pub struct AuditLayer;
impl<S> Layer<S> for AuditLayer {
    type Service = AuditService<S>;
    fn layer(&self, inner: S) -> Self::Service {
        AuditService { inner }
    }
}
#[derive(Clone, Debug)]
pub struct AuditService<S> {
    inner: S,
}
impl<S, B, R> Service<http::Request<B>> for AuditService<S>
where
    S: Service<http::Request<B>, Response = http::Response<R>> + Clone + Send + 'static,
    S::Future: Send + 'static,
    S::Error: Into<Error> + Send,
    B: Send + 'static,
    R: Send + 'static,
{
    type Response = http::Response<R>;
    type Error = Error;
    type Future = BoxFuture<'static, Result<Self::Response, Error>>;
    fn poll_ready(
        &mut self,
        cx: &mut std::task::Context<'_>,
    ) -> std::task::Poll<Result<(), Error>> {
        self.inner.poll_ready(cx).map_err(Into::into)
    }
    fn call(&mut self, request: http::Request<B>) -> Self::Future {
        let clone = self.inner.clone();
        let mut inner = std::mem::replace(&mut self.inner, clone);
        Box::pin(async move {
            if !enabled()
                || (request.method() == http::Method::GET
                    && request.uri().path().starts_with("/energy/audit/receipts/"))
            {
                return inner.call(request).await.map_err(Into::into);
            }
            let route = request.uri().path().to_string();
            let mut parts = route.split('/').skip(1);
            let service = parts.next().unwrap_or("").to_string();
            let method = parts.next().unwrap_or("").to_string();
            let request_headers = request.headers().clone();
            let id = intent(&service, &method, &request_headers).await?;
            // The handler is not invoked until the intent transaction is committed.
            let mut response = inner.call(request).await.map_err(Into::into)?;
            fault("after-handler-before-headers").await;
            headers(&id, &service, &method, response.headers()).await?;
            response
                .headers_mut()
                .insert("x-ei-audit-receipt", id.parse()?);
            response.headers_mut().insert(
                "x-ei-audit-state",
                http::HeaderValue::from_static("RESPONSE_HEADERS_DURABLE"),
            );
            Ok(response)
        })
    }
}

// One Redis write with a deterministic event ID. Existing bytes must match before deduplication.
const DELIVER: &str = r#"
local rows=redis.call('XRANGE',KEYS[1],ARGV[1],ARGV[1])
if #rows>0 then
 local f=rows[1][2]
 if #f~=6 or f[1]~='request' or f[2]~=ARGV[2] or f[3]~='event' or f[4]~=ARGV[3] or f[5]~='sha256' or f[6]~=ARGV[4] then return redis.error_reply('AUDIT_DELIVERY_CONFLICT') end
 return rows[1][1]
end
return redis.call('XADD',KEYS[1],ARGV[1],'request',ARGV[2],'event',ARGV[3],'sha256',ARGV[4])
"#;
pub async fn drain() -> Result<usize> {
    if !enabled() {
        bail!("Durable audit mode required")
    }
    let scope = scope()?;
    let key = format!("{}api:stream:request", scope);
    let mut count = 0;
    for _ in 0..64 {
        let mut client = db().await?;
        let tx = client.transaction().await?;
        let locked: bool = tx
            .query_one(
                "SELECT pg_try_advisory_xact_lock(hashtextextended($1,0))",
                &[&scope],
            )
            .await?
            .get(0);
        if !locked {
            break;
        }
        let rows=tx.query("SELECT e.seq,e.receipt::text,e.phase,e.payload,e.payload_sha FROM ei_audit_outbox e JOIN ei_audit_receipts r ON r.id=e.receipt WHERE r.scope=$1 AND e.delivered_id IS NULL ORDER BY e.seq LIMIT 1 FOR UPDATE OF e",&[&scope]).await?;
        if rows.is_empty() {
            break;
        }
        let row = &rows[0];
        let seq: i64 = row.get(0);
        let id: String = row.get(1);
        let phase: String = row.get(2);
        let data: Vec<u8> = row.get(3);
        let hash: String = row.get(4);
        if hex::encode(Sha256::digest(&data)) != hash {
            bail!("Outbox payload integrity mismatch")
        }
        let stream_id = format!("{}-0", seq);
        let event = format!("{}:{}", id, phase);
        let mut redis = crate::energy_secure::redis_connect().await?;
        let delivered: String = tokio::time::timeout(
            Duration::from_secs(8),
            redis::cmd("EVAL")
                .arg(DELIVER)
                .arg(1)
                .arg(&key)
                .arg(&stream_id)
                .arg(&data)
                .arg(&event)
                .arg(&hash)
                .query_async(&mut redis),
        )
        .await??;
        if delivered != stream_id {
            bail!("Unexpected delivery receipt")
        }
        fault("after-redis-publish").await;
        tx.execute(
            "UPDATE ei_audit_outbox SET delivered_id=$2 WHERE seq=$1 AND delivered_id IS NULL",
            &[&seq, &delivered],
        )
        .await?;
        tx.commit().await?;
        count += 1;
    }
    Ok(count)
}
pub async fn reconciliation_event(
    tx: &tokio_postgres::Transaction<'_>,
    id: &str,
    operation: &str,
    result_sha: &str,
) -> Result<()> {
    let record = chirpstack_api::stream::ApiRequestLog {
        service: "energy.audit".into(),
        method: "Reconcile".into(),
        metadata: [
            ("audit_receipt".into(), id.into()),
            ("audit_phase".into(), "RECONCILIATION".into()),
            ("governed_operation_id".into(), operation.into()),
            ("result_sha256".into(), result_sha.into()),
        ]
        .into_iter()
        .collect(),
    };
    event(tx, id, "RECONCILIATION", &record.encode_to_vec()).await
}
pub async fn retirement_event(
    tx: &tokio_postgres::Transaction<'_>,
    id: &str,
    operation: &str,
    result_sha: &str,
) -> Result<()> {
    let record = chirpstack_api::stream::ApiRequestLog {
        service: "energy.audit".into(),
        method: "PublishOperationalRetirement".into(),
        metadata: [
            ("audit_receipt".into(), id.into()),
            ("audit_phase".into(), "OPERATIONAL_RETIREMENT".into()),
            ("governed_operation_id".into(), operation.into()),
            ("result_sha256".into(), result_sha.into()),
        ]
        .into_iter()
        .collect(),
    };
    event(tx, id, "OPERATIONAL_RETIREMENT", &record.encode_to_vec()).await
}
pub async fn receipt(
    axum::extract::Path(id): axum::extract::Path<String>,
) -> Result<axum::Json<serde_json::Value>, (http::StatusCode, String)> {
    async fn read(id: &str) -> Result<serde_json::Value> {
        if !enabled() {
            bail!("Durable audit unavailable")
        };
        Uuid::parse_str(id)?;
        let scope = scope()?;
        let who = identity()?;
        let mut client = db().await?;
        let snapshot = client
            .build_transaction()
            .isolation_level(tokio_postgres::IsolationLevel::RepeatableRead)
            .read_only(true)
            .start()
            .await?;
        let row=snapshot.query_opt("SELECT state,service,method,created_at::text FROM ei_audit_receipts WHERE id=$1::text::uuid AND scope=$2 AND identity_sha=$3",&[&id,&scope,&who]).await?.context("Receipt not found in assigned scope")?;
        let events=snapshot.query("SELECT seq,phase,payload_sha,delivered_id FROM ei_audit_outbox WHERE receipt=$1::text::uuid ORDER BY seq",&[&id]).await?;
        let records:Vec<_>=events.iter().map(|r|serde_json::json!({"sequence":r.get::<_,i64>(0),"phase":r.get::<_,String>(1),"sha256":r.get::<_,String>(2),"redisStreamID":r.get::<_,Option<String>>(3)})).collect();
        let binding=snapshot.query_opt("SELECT operation_id,binding_sha FROM ei_governed_operations WHERE receipt=$1::text::uuid",&[&id]).await?;
        let governed=binding.map(|r|serde_json::json!({"operationId":r.get::<_,String>(0),"bindingSHA256":r.get::<_,String>(1)}));
        let review=snapshot.query_opt("SELECT result,result_sha FROM ei_audit_reconciliations WHERE receipt=$1::text::uuid",&[&id]).await?;
        let reconciliation: Option<serde_json::Value> = if let Some(r) = review {
            let encoded: String = r.get(0);
            if hex::encode(Sha256::digest(encoded.as_bytes())) != r.get::<_, String>(1) {
                bail!("Reconciliation receipt integrity mismatch")
            };
            Some(serde_json::from_str(&encoded)?)
        } else {
            None
        };
        let publication=snapshot.query_opt("SELECT result,result_sha FROM ei_operational_publications WHERE receipt=$1::text::uuid",&[&id]).await?;
        let retirement: Option<serde_json::Value> = if let Some(r) = publication {
            let encoded: String = r.get(0);
            if hex::encode(Sha256::digest(encoded.as_bytes())) != r.get::<_, String>(1) {
                bail!("Operational publication integrity mismatch")
            }
            Some(serde_json::from_str(&encoded)?)
        } else {
            None
        };
        snapshot.commit().await?;
        Ok(
            serde_json::json!({"receipt":id,"state":row.get::<_,String>(0),"service":row.get::<_,String>(1),"method":row.get::<_,String>(2),"delivery":if records.iter().all(|r|!r["redisStreamID"].is_null()){"DELIVERED"}else{"PENDING"},"requiresReconciliation":row.get::<_,String>(0)=="INTENT"&&reconciliation.is_none()&&retirement.is_none(),"requiresOperationalReconciliation":row.get::<_,String>(0)=="INTENT"&&retirement.is_none(),"operationalRetirement":retirement,"originalHttpCompletionUnknown":row.get::<_,String>(0)=="INTENT","governedBinding":governed,"auditReconciliation":reconciliation,"events":records,"operationReplayAuthorized":false,"responseScope":"HEADERS_ONLY","recordedAtDatabaseClock":row.get::<_,String>(3),"deliveryEvidence":"CONFIRMED_MARK_NOT_CURRENT_REDIS_LIVENESS"}),
        )
    }
    read(&id).await.map(axum::Json).map_err(|_| {
        (
            http::StatusCode::SERVICE_UNAVAILABLE,
            "Receipt unavailable; no delivery or operation outcome inferred".into(),
        )
    })
}
