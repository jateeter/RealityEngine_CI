//! Authority attestations and accountable audit reconciliation. No execution authority.
use anyhow::{Context as _, Result, bail};
use base64::{Engine as _, engine::general_purpose::STANDARD};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    fs,
    process::Stdio,
    time::{Duration, SystemTime, UNIX_EPOCH},
};
use uuid::Uuid;
pub(crate) fn now() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis() as i64
}
pub(crate) fn digest(bytes: &[u8]) -> String {
    hex::encode(Sha256::digest(bytes))
}
pub(crate) fn sha(v: &Value) -> Result<String> {
    Ok(digest(&serde_json::to_vec(v)?))
}
pub(crate) fn text<'a>(v: &'a Value, k: &str) -> Result<&'a str> {
    v[k].as_str()
        .filter(|s| !s.is_empty())
        .with_context(|| format!("Required {k}"))
}
pub(crate) fn hash(v: &Value, k: &str) -> Result<()> {
    let s = text(v, k)?;
    if s.len() != 64
        || !s
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        bail!("Invalid digest field {k}")
    }
    Ok(())
}
pub(crate) fn scope() -> String {
    crate::config::get().redis.key_prefix.clone()
}
pub(crate) fn identity() -> Result<String> {
    std::env::var("EI_CHIRPSTACK_API_CLIENT_SHA256").context("Assigned identity required")
}
pub fn enabled() -> bool {
    std::env::var("EI_CHIRPSTACK_GOVERNED_BINDING").as_deref() == Ok("required")
}
pub(crate) fn policy() -> Result<Value> {
    let p = std::env::var("EI_CHIRPSTACK_GOVERNANCE_POLICY")
        .context("Explicit governance policy required")?;
    let bytes = fs::read(p)?;
    if bytes.len() > 65536
        || digest(&bytes) != std::env::var("EI_CHIRPSTACK_GOVERNANCE_POLICY_SHA256")?
    {
        bail!("Governance policy pin mismatch")
    }
    let v: Value = serde_json::from_slice(&bytes)?;
    if v["version"] != 1
        || v["scope"] != scope()
        || v["authority"]["keySHA256"] == v["reviewer"]["keySHA256"]
        || v["authority"]["principal"] == v["reviewer"]["principal"]
    {
        bail!("Distinct explicit authority/reviewer roles required")
    }
    let mut key_ids = Vec::new();
    for role in ["authority", "reviewer"] {
        text(&v[role], "principal")?;
        hash(&v[role], "keySHA256")?;
        let bytes = fs::read(text(&v[role], "publicKeyFile")?)?;
        if digest(&bytes) != text(&v[role], "keySHA256")? {
            bail!("Role key pin mismatch")
        }
        let pem = std::str::from_utf8(&bytes)?;
        if pem.matches("-----BEGIN PUBLIC KEY-----").count() != 1
            || pem.matches("-----END PUBLIC KEY-----").count() != 1
        {
            bail!("Public SPKI key required")
        }
        let encoded = pem
            .replace("-----BEGIN PUBLIC KEY-----", "")
            .replace("-----END PUBLIC KEY-----", "")
            .split_whitespace()
            .collect::<String>();
        key_ids.push(digest(&STANDARD.decode(encoded)?));
    }
    if key_ids[0] == key_ids[1] {
        bail!("Authority and reviewer cannot reuse one signing key")
    }
    Ok(v)
}
pub fn prepare(production: bool) -> Result<()> {
    if let Ok(v) = std::env::var("EI_CHIRPSTACK_GOVERNED_BINDING") {
        if v != "required" {
            bail!("Invalid governed binding mode")
        }
    }
    if production && !enabled() {
        bail!("Governed binding profile required for normal startup")
    }
    if enabled() {
        policy()?;
    }
    Ok(())
}
pub(crate) async fn verify(envelope: &Value, role: &str) -> Result<Value> {
    if !enabled() {
        bail!("Governed binding required")
    }
    if envelope.as_object().map(|m| m.len()) != Some(2) {
        bail!("Exact signed envelope required")
    }
    let body = &envelope["body"];
    let p = policy()?;
    if body["signerPrincipal"] != p[role]["principal"] || body["scope"] != scope() {
        bail!("Signer or scope differs")
    }
    let issued = body["issuedAtMs"]
        .as_i64()
        .context("Issued time required")?;
    let expires = body["expiresAtMs"].as_i64().context("Expiry required")?;
    if issued > now() || expires <= now() || expires <= issued || expires - issued > 3600000 {
        bail!("Expired or invalid signed decision")
    }
    let key = fs::read(text(&p[role], "publicKeyFile")?)?;
    if digest(&key) != text(&p[role], "keySHA256")? {
        bail!("Signing key pin mismatch")
    }
    let signature = STANDARD.decode(text(envelope, "signatureBase64")?)?;
    if signature.len() > 4096 {
        bail!("Signature bound exceeded")
    }
    let bytes = serde_json::to_vec(body)?;
    if bytes.len() > 65536 {
        bail!("Signed body bound exceeded")
    }
    let directory = std::env::temp_dir().join(format!("ei-governance-{}", Uuid::new_v4()));
    #[cfg(unix)]
    {
        use std::os::unix::fs::DirBuilderExt;
        fs::DirBuilder::new().mode(0o700).create(&directory)?;
    }
    #[cfg(not(unix))]
    fs::create_dir(&directory)?;
    let keyfile = directory.join("public.pem");
    let sigfile = directory.join("signature.der");
    fs::write(&keyfile, key)?;
    fs::write(&sigfile, signature)?;
    let bodyfile = directory.join("body.json");
    fs::write(&bodyfile, &bytes)?;
    let k = keyfile.clone();
    let sig = sigfile.clone();
    let status = tokio::task::spawn_blocking(move || -> Result<bool> {
        let mut child = std::process::Command::new("/usr/bin/openssl")
            .args(["dgst", "-sha384", "-verify"])
            .arg(k)
            .arg("-signature")
            .arg(sig)
            .arg(bodyfile)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()?;
        let start = std::time::Instant::now();
        loop {
            if let Some(status) = child.try_wait()? {
                return Ok(status.success());
            }
            if start.elapsed() > Duration::from_secs(5) {
                let _ = child.kill();
                let _ = child.wait();
                bail!("Verification timeout")
            }
            std::thread::sleep(Duration::from_millis(10));
        }
    })
    .await;
    for name in ["body.json", "public.pem", "signature.der"] {
        let _ = fs::remove_file(directory.join(name));
    }
    let _ = fs::remove_dir(directory);
    if !status?? {
        bail!("Signed governance verification failed")
    }
    Ok(body.clone())
}
pub(crate) fn archived(envelope: &Value, role: &str) -> Result<String> {
    let p = policy()?;
    let bytes = fs::read(text(&p[role], "publicKeyFile")?)?;
    if digest(&bytes) != text(&p[role], "keySHA256")? {
        bail!("Archived role key changed")
    }
    Ok(serde_json::to_string(
        &json!({"signedEnvelope":envelope,"policySHA256":std::env::var("EI_CHIRPSTACK_GOVERNANCE_POLICY_SHA256")?,"publicKeySHA256":p[role]["keySHA256"],"publicKeyPEM":std::str::from_utf8(&bytes)?}),
    )?)
}
pub async fn import(path: &str) -> Result<()> {
    let bytes = fs::read(path)?;
    if bytes.len() > 65536 {
        bail!("Governance envelope bound exceeded")
    }
    let envelope: Value = serde_json::from_slice(&bytes)?;
    if serde_json::to_vec(&envelope)? != bytes {
        bail!("Canonical unique-key envelope required")
    }
    let body = verify(&envelope, "authority").await?;
    let op = text(&body, "operationId")?;
    if op.len() > 128
        || !op
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_.:-".contains(&b))
    {
        bail!("Invalid operation ID")
    }
    let namespace = scope();
    let mut client = crate::energy_outbox::db().await?;
    let tx = client.transaction().await?;
    tx.query_one(
        "SELECT pg_advisory_xact_lock(hashtextextended($1,0))",
        &[&namespace],
    )
    .await?;
    if body["kind"] == "EI_GOVERNED_AUDIT_BINDING" {
        if body["operationalAuthorizationIssued"] != false
            || body["bindingPurpose"] != "AUDIT_CORRELATION_ONLY"
            || body["clientCertificateSHA256"] != identity()?
        {
            bail!("Audit identity/purpose differs")
        }
        for k in [
            "writerScopeSHA256",
            "commandSHA256",
            "plantBindingSHA256",
            "expectedStateSHA256",
        ] {
            hash(&body, k)?;
        }
        for k in [
            "actionId",
            "sourceId",
            "authorityId",
            "enrollmentId",
            "service",
            "method",
        ] {
            text(&body, k)?;
        }
        let command_text = text(&body, "commandEnvelopeCanonical")?;
        if command_text.len() > 4096
            || digest(command_text.as_bytes()) != text(&body, "commandSHA256")?
        {
            bail!("Original command bytes differ")
        }
        let command: Value = serde_json::from_str(command_text)?;
        if command["plantBindingSHA256"] != body["plantBindingSHA256"]
            || command["command"]["id"] != op
            || command["command"]["expectedStateSHA256"] != body["expectedStateSHA256"]
        {
            bail!("Original command/plant/state joins differ")
        }
        let encoded = serde_json::to_string(&body)?;
        let hash = sha(&body)?;
        let who = identity()?;
        let expires = body["expiresAtMs"].as_i64().unwrap();
        let old = tx
            .query_opt(
                "SELECT binding_sha FROM ei_governed_operations WHERE scope=$1 AND operation_id=$2",
                &[&namespace, &op],
            )
            .await?;
        if let Some(old) = old {
            if old.get::<_, String>(0) != hash {
                bail!("Conflicting governed registration")
            }
        } else {
            tx.execute("INSERT INTO ei_governed_operations(scope,operation_id,identity_sha,service,method,binding,binding_sha,expires_ms,binding_envelope) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)",&[&namespace,&op,&who,&text(&body,"service")?,&text(&body,"method")?,&encoded,&hash,&expires,&archived(&envelope,"authority")?]).await?;
        }
    } else if body["kind"] == "EI_GOVERNED_RECONCILIATION_EVIDENCE" {
        let id = text(&body, "receiptId")?;
        Uuid::parse_str(id)?;
        for k in [
            "bindingSHA256",
            "authorityEvidenceSHA256",
            "sourceEvidenceSHA256",
            "readbackEvidenceSHA256",
        ] {
            hash(&body, k)?;
        }
        if body["ownerEnded"] != true
            || body["authorityRevoked"] != true
            || body["sourceRetired"] != true
            || body["operationalAuthorizationIssued"] != false
        {
            bail!("Explicit blocked authority/source evidence required")
        }
        let row=tx.query_one("SELECT g.binding_sha,g.receipt::text,r.state FROM ei_governed_operations g JOIN ei_audit_receipts r ON r.id=g.receipt WHERE g.scope=$1 AND g.operation_id=$2 FOR UPDATE OF g,r",&[&namespace,&op]).await?;
        if row.get::<_, String>(0) != text(&body, "bindingSHA256")?
            || row.get::<_, String>(1) != id
            || row.get::<_, String>(2) != "INTENT"
        {
            bail!("Evidence targets a different or resolved receipt")
        }
        let encoded = serde_json::to_string(&body)?;
        let hash = sha(&body)?;
        let old=tx.query_one("SELECT evidence,evidence_sha FROM ei_governed_operations WHERE scope=$1 AND operation_id=$2",&[&namespace,&op]).await?;
        if let Some(previous) = old.get::<_, Option<String>>(0) {
            let previous: Value = serde_json::from_str(&previous)?;
            if old.get::<_, Option<String>>(1).as_deref() != Some(hash.as_str())
                && previous["issuedAtMs"].as_i64().unwrap_or(i64::MAX)
                    >= body["issuedAtMs"].as_i64().unwrap()
            {
                bail!("Non-monotonic authority evidence")
            }
        }
        let signed = archived(&envelope, "authority")?;
        tx.execute("INSERT INTO ei_governed_evidence_history(scope,operation_id,evidence_sha,body,envelope) VALUES($1,$2,$3,$4,$5) ON CONFLICT DO NOTHING",&[&namespace,&op,&hash,&encoded,&signed]).await?;
        tx.execute("UPDATE ei_governed_operations SET evidence=$3,evidence_sha=$4,evidence_envelope=$5 WHERE scope=$1 AND operation_id=$2",&[&namespace,&op,&encoded,&hash,&signed]).await?;
    } else {
        bail!("Unsupported authority statement")
    }
    tx.commit().await?;
    println!("EI_GOVERNANCE_IMPORTED {}", op);
    Ok(())
}
pub async fn reserve(
    tx: &tokio_postgres::Transaction<'_>,
    request: &http::HeaderMap,
    id: &str,
    service: &str,
    method: &str,
) -> Result<Option<String>> {
    let header = request.get("x-ei-governed-operation-id");
    if !enabled() {
        if header.is_some() {
            bail!("Untrusted operation label without governance profile")
        };
        return Ok(None);
    }
    let op = header
        .context("Governed operation header required")?
        .to_str()?;
    let namespace = scope();
    let who = identity()?;
    let row=tx.query_one("SELECT identity_sha,service,method,expires_ms,receipt::text FROM ei_governed_operations WHERE scope=$1 AND operation_id=$2 FOR UPDATE",&[&namespace,&op]).await?;
    if row.get::<_, String>(0) != who
        || row.get::<_, String>(1) != service
        || row.get::<_, String>(2) != method
        || row.get::<_, i64>(3) <= now()
        || row.get::<_, Option<String>>(4).is_some()
    {
        bail!("Governed operation expired, consumed or mismatched")
    }
    tx.execute("UPDATE ei_governed_operations SET receipt=$3::text::uuid WHERE scope=$1 AND operation_id=$2",&[&namespace,&op,&id]).await?;
    tx.execute(
        "UPDATE ei_audit_receipts SET operation_id=$2 WHERE id=$1::text::uuid",
        &[&id, &op],
    )
    .await?;
    Ok(Some(op.to_string()))
}
pub async fn operation(
    axum::extract::Path(op): axum::extract::Path<String>,
) -> Result<axum::Json<Value>, (http::StatusCode, String)> {
    async fn read(op: &str) -> Result<Value> {
        let row=crate::energy_outbox::db().await?.query_one("SELECT binding,receipt::text,binding_envelope FROM ei_governed_operations WHERE scope=$1 AND operation_id=$2 AND identity_sha=$3",&[&scope(),&op,&identity()?]).await?;
        let binding: Value = serde_json::from_str(&row.get::<_, String>(0))?;
        Ok(
            json!({"operationId":op,"binding":binding,"registrationEnvelope":serde_json::from_str::<Value>(&row.get::<_,String>(2))?,"receiptId":row.get::<_,Option<String>>(1),"operationalAuthorizationIssued":false,"controlAction":"DENY"}),
        )
    }
    read(&op).await.map(axum::Json).map_err(|_| {
        (
            http::StatusCode::SERVICE_UNAVAILABLE,
            "Operation mapping unavailable".into(),
        )
    })
}
fn evidence_current(encoded: &str, expected: &str) -> Result<()> {
    let body: Value = serde_json::from_str(encoded)?;
    if sha(&body)? != expected || body["expiresAtMs"].as_i64().unwrap_or(0) <= now() {
        bail!("Stale or altered authority evidence")
    }
    Ok(())
}
pub async fn assess(
    axum::extract::Path(id): axum::extract::Path<String>,
) -> Result<axum::Json<Value>, (http::StatusCode, String)> {
    async fn capture(id: &str) -> Result<Value> {
        let namespace = scope();
        let who = identity()?;
        let mut client = crate::energy_outbox::db().await?;
        let tx = client.transaction().await?;
        tx.query_one(
            "SELECT pg_advisory_xact_lock(hashtextextended($1,0))",
            &[&namespace],
        )
        .await?;
        let row=tx.query_one("SELECT r.state,g.operation_id,g.binding_sha,g.evidence_sha,g.evidence FROM ei_audit_receipts r JOIN ei_governed_operations g ON g.receipt=r.id WHERE r.id=$1::text::uuid AND r.scope=$2 AND r.identity_sha=$3 FOR UPDATE OF r,g",&[&id,&namespace,&who]).await?;
        if row.get::<_, String>(0) != "INTENT" {
            bail!("Unresolved intent required")
        }
        let evidence: String = row
            .get::<_, Option<String>>(3)
            .context("Attested revocation/readback evidence required")?;
        if tx
            .query_opt(
                "SELECT 1 FROM ei_audit_reconciliations WHERE receipt=$1::text::uuid",
                &[&id],
            )
            .await?
            .is_some()
        {
            bail!("Already reconciled")
        }
        evidence_current(
            &row.get::<_, Option<String>>(4)
                .context("Evidence body unavailable")?,
            &evidence,
        )?;
        let proposal = json!({"kind":"EI_AUDIT_RECONCILIATION_PROPOSAL","proposalId":Uuid::new_v4().to_string(),"receiptId":id,"scope":namespace,"clientCertificateSHA256":who,"operationId":row.get::<_,String>(1),"bindingSHA256":row.get::<_,String>(2),"evidenceSHA256":evidence,"receiptState":"INTENT","decision":"RECORD_HOLD_WITHOUT_REPLAY","issuedAtMs":now(),"expiresAtMs":now()+300000,"operationalAuthorizationIssued":false,"controlAction":"DENY"});
        let encoded = serde_json::to_string(&proposal)?;
        let hash = sha(&proposal)?;
        tx.execute("INSERT INTO ei_audit_assessments(id,receipt,proposal,proposal_sha,expires_ms) VALUES($1::text::uuid,$2::text::uuid,$3,$4,$5)",&[&text(&proposal,"proposalId")?,&id,&encoded,&hash,&proposal["expiresAtMs"].as_i64().unwrap()]).await?;
        tx.commit().await?;
        Ok(json!({"proposal":proposal,"proposalSHA256":hash}))
    }
    capture(&id).await.map(axum::Json).map_err(|_| {
        (
            http::StatusCode::CONFLICT,
            "Exact unresolved receipt and current accountable evidence required".into(),
        )
    })
}
pub async fn reconcile(
    axum::extract::Path(id): axum::extract::Path<String>,
    axum::Json(envelope): axum::Json<Value>,
) -> Result<axum::Json<Value>, (http::StatusCode, String)> {
    async fn apply(id: &str, envelope: &Value) -> Result<Value> {
        let body = verify(envelope, "reviewer").await?;
        let decision_id = text(&body, "decisionId")?;
        Uuid::parse_str(decision_id)?;
        if body["kind"] != "EI_AUDIT_RECONCILIATION_DECISION"
            || body["decision"] != "RECORD_HOLD_WITHOUT_REPLAY"
            || body["receiptId"] != id
            || body["operationalAuthorizationIssued"] != false
            || text(&body, "rationale")?.len() > 4096
            || text(&body, "competenceStatement")?.len() > 2048
            || text(&body, "conflictStatement")?.len() > 2048
        {
            bail!("Exact non-authorizing review decision required")
        }
        hash(&body, "proposalSHA256")?;
        let namespace = scope();
        let who = identity()?;
        let mut client = crate::energy_outbox::db().await?;
        let tx = client.transaction().await?;
        tx.query_one(
            "SELECT pg_advisory_xact_lock(hashtextextended($1,0))",
            &[&namespace],
        )
        .await?;
        let decision_sha = sha(envelope)?;
        let target=tx.query_one("SELECT r.state,g.operation_id,g.binding_sha,g.evidence_sha,g.evidence FROM ei_audit_receipts r JOIN ei_governed_operations g ON g.receipt=r.id WHERE r.id=$1::text::uuid AND r.scope=$2 AND r.identity_sha=$3 FOR UPDATE OF r,g",&[&id,&namespace,&who]).await?;
        if target.get::<_, String>(0) != "INTENT" {
            bail!("Unresolved intent required")
        }
        if let Some(old)=tx.query_opt("SELECT decision_sha,result,result_sha FROM ei_audit_reconciliations WHERE receipt=$1::text::uuid",&[&id]).await?{
   let result:String=old.get(1);if old.get::<_,String>(0)!=decision_sha||digest(result.as_bytes())!=old.get::<_,String>(2){bail!("Conflicting or corrupted disposition")};return Ok(serde_json::from_str(&result)?)
  }
        evidence_current(
            &target
                .get::<_, Option<String>>(4)
                .context("Evidence body unavailable")?,
            &target
                .get::<_, Option<String>>(3)
                .context("Evidence digest unavailable")?,
        )?;
        let row=tx.query_one("SELECT proposal,expires_ms FROM ei_audit_assessments WHERE proposal_sha=$1 AND receipt=$2::text::uuid",&[&text(&body,"proposalSHA256")?,&id]).await?;
        let proposed: Value = serde_json::from_str(&row.get::<_, String>(0))?;
        if row.get::<_, i64>(1) <= now()
            || sha(&proposed)? != text(&body, "proposalSHA256")?
            || proposed["operationId"] != target.get::<_, String>(1)
            || proposed["bindingSHA256"] != target.get::<_, String>(2)
            || proposed["evidenceSHA256"]
                != target
                    .get::<_, Option<String>>(3)
                    .context("Evidence unavailable")?
        {
            bail!("Stale or substituted proposal")
        }
        let result = json!({"kind":"EI_ACCOUNTABLE_AUDIT_RECONCILIATION","receiptId":id,"operationId":target.get::<_,String>(1),"decisionId":decision_id,"proposalSHA256":text(&body,"proposalSHA256")?,"decisionSHA256":decision_sha,"reviewerPrincipal":text(&body,"signerPrincipal")?,"reviewerPolicySHA256":std::env::var("EI_CHIRPSTACK_GOVERNANCE_POLICY_SHA256")?,"reviewerKeySHA256":policy()?["reviewer"]["keySHA256"],"rationale":text(&body,"rationale")?,"competenceStatement":text(&body,"competenceStatement")?,"conflictStatement":text(&body,"conflictStatement")?,"disposition":"AUDIT_REVIEWED_OPERATION_HELD","auditReconciliationComplete":true,"evidenceBasis":"AUTHORITY_SIGNED_EXTERNAL_ATTESTATION_NOT_NATIVE_REOBSERVATION","underlyingOperationOutcome":"UNRESOLVED_NOT_INFERRED","controlAction":"DENY","commandRetried":false,"ackWritten":false,"permissionRestored":false,"operationalAuthorizationIssued":false});
        let encoded = serde_json::to_string(&result)?;
        let result_sha = digest(encoded.as_bytes());
        let signed = archived(envelope, "reviewer")?;
        tx.execute("INSERT INTO ei_audit_reconciliations(receipt,decision_id,proposal_sha,decision_sha,decision,result,result_sha) VALUES($1::text::uuid,$2::text::uuid,$3,$4,$5,$6,$7)",&[&id,&decision_id,&text(&body,"proposalSHA256")?,&decision_sha,&signed,&encoded,&result_sha]).await?;
        crate::energy_outbox::reconciliation_event(
            &tx,
            id,
            &target.get::<_, String>(1),
            &result_sha,
        )
        .await?;
        crate::energy_outbox::fault("before-reconciliation-commit").await;
        tx.commit().await?;
        crate::energy_outbox::fault("after-reconciliation-commit").await;
        Ok(result)
    }
    apply(&id, &envelope).await.map(axum::Json).map_err(|_| {
        (
            http::StatusCode::CONFLICT,
            "Signed current accountable disposition required; operation remains blocked".into(),
        )
    })
}
