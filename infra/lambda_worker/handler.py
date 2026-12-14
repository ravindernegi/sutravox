import json
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

def lambda_handler(event, context):
    """Consumes SQS batches with partial-batch failure reporting."""
    batch_item_failures = []
    for record in event.get("Records", []):
        msg_id = record["messageId"]
        try:
            body = json.loads(record["body"])
            logger.info(
                f"[SutraVox SQS->Lambda] Action={body['action_type']} | "
                f"Tenant={body['tenant_id']} | IdempotencyKey={body['idempotency_key']}"
            )
            # Day 2 will persist idempotent ticket/refund state into PostgreSQL
        except Exception as exc:
            logger.error(f"Failed processing SQS message {msg_id}: {exc}")
            batch_item_failures.append({"itemIdentifier": msg_id})
    return {"batchItemFailures": batch_item_failures}