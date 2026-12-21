//! Native publication of externally verified nominal retirement. Never an ACK or grant.
use crate::energy_governance::{
    archived, digest, hash, identity, policy, scope, sha, text, verify,
};
use anyhow::{Context as _, Result, bail};
use serde_json::{Value, json};
use uuid::Uuid;

fn receipt_body(body: &Value, original_binding: &Value, id: &str) -> Result<Value> {
    if body["kind"] != "EI_OPERATIONAL_RETIREMENT_PUBLICATION"
        || body["operationalAuthorizationIssued"] != false
        || text(body, "receiptId")? != id
    {
        bail!("Exact non-authorizing publication required")
    }
    Uuid::parse_str(text(body, "publicationId")?)?;
    for key in ["bindingSHA256", "operationalReceiptSHA256"] {
        hash(body, key)?;
    }
    let encoded = text(body, "operationalReceiptCanonical")?;
    if encoded.len() > 56000
        || digest(encoded.as_bytes()) != text(body, "operationalReceiptSHA256")?
    {
        bail!("Original operational receipt bytes differ")
    }
    let r: Value = serde_json::from_str(encoded)?;
    let p = &r["proposal"];
    let facts = &p["facts"];
    let w = &r["reviewWitness"];
    let review = &w["review"];
    if r["kind"] != "EI_OPERATIONALLY_RECONCILED_NOMINAL_SCOPE"
        || r["serviceStage"] != "RETIRED"
        || r["serviceRetired"] != true
        || r["simulationOnly"] != true
        || r["controlAction"] != "DENY"
        || r["nativeAuditDispositionUpdated"] != false
        || r["publicationStatus"] != "PENDING_EXPLICIT_EXPORT"
        || r["operationId"] != body["operationId"]
        || r["auditReceiptId"] != id
        || p["operationId"] != body["operationId"]
        || p["auditReceiptId"] != id
        || p["kind"] != "EI_OPERATIONAL_RECONCILIATION_PROPOSAL"
        || p["decision"] != "RETIRE_ORIGINAL_NOMINAL_SCOPE_WITHOUT_REPLAY"
        || p["operationalAuthorizationIssued"] != false
        || p["controlAction"] != "DENY"
        || p["bindingSHA256"] != body["bindingSHA256"]
        || sha(p)? != r["proposalSHA256"]
        || sha(w)? != r["reviewWitnessSHA256"]
        || facts["profile"] != "PINNED_AC01_FIRST_WINDOW_LOCAL_SIMULATION"
        || facts["scope"] != original_binding["writerScopeSHA256"]
        || facts["plantBindingSHA256"] != original_binding["plantBindingSHA256"]
        || facts["nativeResourceFate"] != "ALL_FIVE_ORIGINAL_ISOLATED_PROCESSES_ENDED"
        || facts["externalActuationScope"] != "NONE_LOCAL_SIMULATOR_ONLY"
    {
        bail!("Operational receipt/proposal/original identity joins differ")
    }
    for key in [
        "commandRetried",
        "ackWritten",
        "plantModified",
        "intentModified",
        "utilityModified",
        "permissionRestored",
        "newOperatingScopeAuthorized",
        "operationalAuthorizationIssued",
        "domainAdmission",
    ] {
        if r[key] != false {
            bail!("Publication cannot claim replay, mutation, authority or admission")
        }
    }
    let outcome = text(&r, "outcome")?;
    if ![
        "ABORTED_NO_LOCAL_COMMIT",
        "COMMITTED_ACK_MISSING_RETAINED",
        "COMMITTED_ACK_PRESERVED",
    ]
    .contains(&outcome)
        || facts["outcome"] != outcome
    {
        bail!("Unsupported nominal retirement outcome")
    }
    let configured = policy()?;
    let reviewer = &configured["operationalReviewer"];
    let account = reviewer["accountId"]
        .as_u64()
        .context("Pinned operational reviewer account required")?;
    if account == 0
        || reviewer["provider"] != "github"
        || review["user"]["id"].as_u64() != Some(account)
        || review["user"]["login"] != text(reviewer, "login")?
        || w["kind"] != "AUTHENTICATED_GITHUB_EXACT_HEAD_REVIEW"
        || review["state"] != "APPROVED"
        || w["humanIndependenceClaimed"] != false
        || w["author"]["id"].as_u64() == Some(account)
        || review["commit_id"] != p["review"]["headCommit"]
        || w["headCommit"] != p["review"]["headCommit"]
        || w["repository"] != p["review"]["repository"]
        || w["pullRequest"] != p["review"]["pullRequest"]
        || !text(review, "body")?.lines().any(|line| {
            line == format!(
                "EI-OPERATIONAL-RECONCILIATION-SHA256: {}",
                r["proposalSHA256"].as_str().unwrap_or("")
            )
        })
    {
        bail!("Appointed exact-head exact-proposal review witness required")
    }
    Ok(r)
}

pub async fn publish(
    axum::extract::Path(id): axum::extract::Path<String>,
    axum::Json(envelope): axum::Json<Value>,
) -> Result<axum::Json<Value>, (http::StatusCode, String)> {
    async fn write(id: &str, envelope: &Value) -> Result<Value> {
        Uuid::parse_str(id)?;
        let body = verify(envelope, "authority").await?;
        let namespace = scope();
        let who = identity()?;
        let mut client = crate::energy_outbox::db().await?;
        let tx = client.transaction().await?;
        tx.query_one(
            "SELECT pg_advisory_xact_lock(hashtextextended($1,0))",
            &[&namespace],
        )
        .await?;
        let row=tx.query_one("SELECT g.operation_id,g.binding_sha,g.binding,r.state FROM ei_governed_operations g JOIN ei_audit_receipts r ON r.id=g.receipt WHERE r.id=$1::text::uuid AND r.scope=$2 AND r.identity_sha=$3 AND g.scope=$2 AND g.identity_sha=$3 FOR UPDATE OF r,g",&[&id,&namespace,&who]).await?;
        if body["operationId"] != row.get::<_, String>(0)
            || body["bindingSHA256"] != row.get::<_, String>(1)
            || row.get::<_, String>(3) != "INTENT"
        {
            bail!("Publication targets different or resolved original audit intent")
        }
        let binding: Value = serde_json::from_str(&row.get::<_, String>(2))?;
        let original = receipt_body(&body, &binding, id)?;
        let body_sha = sha(&body)?;
        if let Some(old)=tx.query_opt("SELECT body_sha,result,result_sha FROM ei_operational_publications WHERE receipt=$1::text::uuid",&[&id]).await? {
            if old.get::<_,String>(0)!=body_sha { bail!("Conflicting immutable operational publication") }
            let encoded:String=old.get(1);
            if digest(encoded.as_bytes())!=old.get::<_,String>(2){bail!("Stored operational result differs")}
            return Ok(serde_json::from_str(&encoded)?);
        }
        let result = json!({"kind":"EI_NATIVE_OPERATIONAL_RETIREMENT_PUBLICATION","publicationId":body["publicationId"],
            "receiptId":id,"operationId":body["operationId"],"bindingSHA256":body["bindingSHA256"],
            "bodySHA256":body_sha,"operationalReceiptSHA256":body["operationalReceiptSHA256"],
            "proposalSHA256":original["proposalSHA256"],"outcome":original["outcome"],
            "disposition":"NOMINAL_OPERATIONAL_RETIREMENT_PUBLISHED","serviceRetired":true,"simulationOnly":true,
            "authorityPrincipal":body["signerPrincipal"],"authorityKeySHA256":policy()?["authority"]["keySHA256"],
            "evidenceBasis":"PINNED_AUTHORITY_ATTESTS_ORIGINAL_DURABLE_RECEIPT_READBACK_NOT_NATIVE_REOBSERVATION",
            "originalHttpState":"INTENT","originalHttpCompletionInferred":false,"controlAction":"DENY",
            "commandRetried":false,"ackWritten":false,"permissionRestored":false,"operationalAuthorizationIssued":false,"domainAdmission":false});
        let encoded = serde_json::to_string(&result)?;
        let result_sha = sha(&result)?;
        tx.execute("INSERT INTO ei_operational_publications(receipt,publication_id,operation_id,body_sha,operational_receipt_sha,authority_archive,result,result_sha) VALUES($1::text::uuid,$2::text::uuid,$3,$4,$5,$6,$7,$8)",
            &[&id,&text(&body,"publicationId")?,&text(&body,"operationId")?,&body_sha,&text(&body,"operationalReceiptSHA256")?,&archived(envelope,"authority")?,&encoded,&result_sha]).await?;
        crate::energy_outbox::retirement_event(&tx, id, text(&body, "operationId")?, &result_sha)
            .await?;
        crate::energy_outbox::fault("before-operational-publication-commit").await;
        tx.commit().await?;
        crate::energy_outbox::fault("after-operational-publication-commit").await;
        Ok(result)
    }
    write(&id, &envelope)
        .await
        .map(axum::Json)
        .map_err(|error| {
            tracing::warn!(error=%error,"Operational publication refused");
            (
                http::StatusCode::CONFLICT,
                "Exact signed operational retirement publication required; no action authorized"
                    .into(),
            )
        })
}
