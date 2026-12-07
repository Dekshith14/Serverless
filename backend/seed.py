from __future__ import annotations

import json
import time
from sqlalchemy.orm import Session

from backend.models.function import Execution, Function

DEMO_FUNCTIONS = [
    {
        "name": "order-payload-validator",
        "route": "validate-order",
        "language": "python",
        "timeout": 15,
        "memory_limit_mb": 128,
        "cpu_quota": 0.5,
        "virtualization": "process",
        "code": '''def main(event):
    items = event.get("items", [])
    currency = event.get("currency", "USD").upper()
    if not isinstance(items, list) or len(items) == 0:
        print("Validation failed: empty items list")
        return {"valid": False, "error": "items must be a non-empty list"}

    subtotal = 0.0
    normalized = []
    for item in items:
        qty = int(item.get("qty", 1))
        unit_price = float(item.get("price", 0))
        line_total = round(qty * unit_price, 2)
        subtotal += line_total
        normalized.append({
            "sku": item.get("sku", "UNKNOWN"),
            "qty": qty,
            "line_total": line_total,
        })

    tax = round(subtotal * 0.08, 2)
    print(f"Validated {len(normalized)} line items in {currency}")
    return {
        "valid": True,
        "currency": currency,
        "subtotal": round(subtotal, 2),
        "tax": tax,
        "total": round(subtotal + tax, 2),
        "items": normalized,
    }
''',
    },
    {
        "name": "webhook-hmac-signer",
        "route": "sign-webhook",
        "language": "python",
        "timeout": 10,
        "memory_limit_mb": 128,
        "cpu_quota": 0.5,
        "virtualization": "process",
        "env_vars": {"SIGNING_ALGORITHM": "sha256"},
        "code": '''import hashlib
import hmac
import json
import os
import time

def main(event):
    secret = event.get("secret", "whsec_demo_signing_key")
    payload = event.get("payload", {"event": "invoice.paid", "amount": 4900})
    timestamp = int(time.time())
    canonical = f"{timestamp}.{json.dumps(payload, sort_keys=True, separators=(',', ':'))}"
    signature = hmac.new(
        secret.encode("utf-8"),
        canonical.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    algo = os.environ.get("SIGNING_ALGORITHM", "sha256")
    print(f"Signed payload at t={timestamp} using {algo}")
    return {
        "algorithm": algo,
        "timestamp": timestamp,
        "header": f"t={timestamp},v1={signature}",
        "signature": signature,
    }
''',
    },
    {
        "name": "prime-compute-bench",
        "route": "prime-bench",
        "language": "javascript",
        "timeout": 20,
        "memory_limit_mb": 128,
        "cpu_quota": 0.5,
        "virtualization": "process",
        "code": '''function main(event) {
  const limit = Math.min(Number(event.limit || 25000), 200000);
  const sieve = new Uint8Array(limit + 1);
  let count = 0;
  for (let i = 2; i <= limit; i++) {
    if (sieve[i] === 0) {
      count++;
      for (let j = i * i; j <= limit; j += i) {
        sieve[j] = 1;
      }
    }
  }
  console.log(`Counted ${count} primes up to ${limit}`);
  return {
    limit,
    primes_found: count,
    runtime_hint: "node-v20"
  };
}
''',
    },
]


def seed_demo_data(db: Session, execution_manager) -> None:
    """Populate realistic starter functions and initial telemetry when DB is empty."""
    existing_count = db.query(Function).count()
    if existing_count > 0:
        return

    caps = execution_manager.get_runtime_capabilities()
    node_ok = caps["host"]["node_available"]

    now = time.time()
    created_funcs = []

    for idx, spec in enumerate(DEMO_FUNCTIONS):
        lang = spec["language"]
        if lang == "javascript" and not node_ok:
            continue

        fn = Function(
            name=spec["name"],
            route=spec["route"],
            language=lang,
            code=spec["code"],
            timeout=spec["timeout"],
            memory_limit_mb=spec["memory_limit_mb"],
            cpu_quota=spec["cpu_quota"],
            network_enabled=False,
            env_vars=json.dumps(spec.get("env_vars", {})),
            virtualization=spec["virtualization"],
            version=1,
            is_active=True,
            build_status="ready",
            build_log="Staged starter function",
            created_at=now - (3600 * (3 - idx)),
            updated_at=now - (3600 * (3 - idx)),
        )
        db.add(fn)
        db.commit()
        db.refresh(fn)
        created_funcs.append(fn)

    # Execute each starter function twice (1 cold + 1 warm) for authentic baseline telemetry
    sample_payloads = {
        "order-payload-validator": {
            "currency": "USD",
            "items": [{"sku": "SKU-101", "qty": 2, "price": 24.5}],
        },
        "webhook-hmac-signer": {"payload": {"event": "deployment.ready", "id": "dep_901"}},
        "prime-compute-bench": {"limit": 15000},
    }

    for fn in created_funcs:
        payload = sample_payloads.get(fn.name, {})
        for _ in range(2):
            try:
                t0 = time.time()
                res = execution_manager.execute(fn, payload)
                t1 = time.time()
                db.add(
                    Execution(
                        function_id=fn.id,
                        version=fn.version,
                        start_time=t0,
                        end_time=t1,
                        execution_time=res.total_time_ms,
                        init_time_ms=res.init_time_ms,
                        exec_duration_ms=res.exec_duration_ms,
                        is_cold_start=res.is_cold_start,
                        status="success",
                        stdout=res.stdout,
                        stderr=res.stderr,
                        memory_peak_mb=res.memory_peak_mb,
                        virtualization=res.runtime,
                        request_payload=json.dumps(payload),
                        response_payload=json.dumps(res.output),
                    )
                )
                db.commit()
            except Exception:
                db.rollback()
