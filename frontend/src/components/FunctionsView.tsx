import { useEffect, useMemo, useState } from "react";
import {
  Check,
  Copy,
  Play,
  Plus,
  Search,
  Trash2,
} from "lucide-react";
import { api } from "../api";
import type {
  FunctionPayload,
  FunctionWithExecutions,
  InvocationResponse,
  LanguageId,
  RuntimeCapabilitiesResponse,
  RuntimeId,
  ServerlessFunction,
} from "../types";
import { RuntimeBadge, StatusDot, TimingSplitBar } from "./RuntimeBadge";

const PYTHON_TEMPLATE = `def main(event):
    name = event.get("name", "world")
    print(f"Handling request for {name}")
    return {
        "message": f"Hello, {name}",
        "received": event,
    }
`;

const JS_TEMPLATE = `function main(event) {
  const name = event.name || "world";
  console.log(\`Handling request for \${name}\`);
  return {
    message: \`Hello, \${name}\`,
    received: event,
  };
}
`;

const SAMPLE_INPUTS: Record<string, string> = {
  "order-payload-validator": JSON.stringify(
    {
      currency: "USD",
      items: [
        { sku: "SKU-101", qty: 2, price: 24.5 },
        { sku: "SKU-204", qty: 1, price: 19.0 },
      ],
    },
    null,
    2
  ),
  "webhook-hmac-signer": JSON.stringify(
    {
      secret: "whsec_demo_signing_key",
      payload: { event: "invoice.paid", amount: 4900 },
    },
    null,
    2
  ),
  "prime-compute-bench": JSON.stringify({ limit: 25000 }, null, 2),
};

interface FunctionsViewProps {
  functions: ServerlessFunction[];
  capabilities: RuntimeCapabilitiesResponse | null;
  onRefresh: () => Promise<void>;
}

export function FunctionsView({
  functions,
  capabilities,
  onRefresh,
}: FunctionsViewProps) {
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<number | null>(
    functions[0]?.id ?? null
  );
  const [detail, setDetail] = useState<FunctionWithExecutions | null>(null);
  const [activeTab, setActiveTab] = useState<"invoke" | "config" | "history">(
    "invoke"
  );
  const [creating, setCreating] = useState(false);

  // Invoke state
  const [payloadText, setPayloadText] = useState('{\n  "name": "sandbox"\n}');
  const [runtimeOverride, setRuntimeOverride] = useState<string>("");
  const [invoking, setInvoking] = useState(false);
  const [invokeResult, setInvokeResult] = useState<InvocationResponse | null>(
    null
  );
  const [invokeError, setInvokeError] = useState<string | null>(null);
  const [copiedCurl, setCopiedCurl] = useState(false);

  // Form state (used for both Create and Edit)
  const [formName, setFormName] = useState("");
  const [formRoute, setFormRoute] = useState("");
  const [formLanguage, setFormLanguage] = useState<LanguageId>("python");
  const [formCode, setFormCode] = useState(PYTHON_TEMPLATE);
  const [formTimeout, setFormTimeout] = useState(30);
  const [formMemory, setFormMemory] = useState(128);
  const [formCpu, setFormCpu] = useState(0.5);
  const [formNetwork, setFormNetwork] = useState(false);
  const [formRuntime, setFormRuntime] = useState<RuntimeId>("process");
  const [formEnvRows, setFormEnvRows] = useState<
    Array<{ key: string; value: string }>
  >([]);
  const [saving, setSaving] = useState(false);
  const [formMessage, setFormMessage] = useState<{
    type: "ok" | "err";
    text: string;
  } | null>(null);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return functions;
    return functions.filter(
      (f) =>
        f.name.toLowerCase().includes(q) ||
        f.route.toLowerCase().includes(q) ||
        f.language.toLowerCase().includes(q)
    );
  }, [functions, search]);

  useEffect(() => {
    if (!creating && functions.length > 0 && selectedId === null) {
      setSelectedId(functions[0].id);
    }
  }, [functions, selectedId, creating]);

  const loadDetail = async (id: number) => {
    try {
      const fn = await api.getFunction(id);
      setDetail(fn);
      setFormName(fn.name);
      setFormRoute(fn.route);
      setFormLanguage(fn.language);
      setFormCode(fn.code);
      setFormTimeout(fn.timeout);
      setFormMemory(fn.memory_limit_mb);
      setFormCpu(fn.cpu_quota);
      setFormNetwork(fn.network_enabled);
      setFormRuntime(fn.virtualization);
      setFormEnvRows(
        Object.entries(fn.env_vars || {}).map(([key, value]) => ({
          key,
          value,
        }))
      );
      setPayloadText(
        SAMPLE_INPUTS[fn.name] || JSON.stringify({ name: "sandbox" }, null, 2)
      );
      setInvokeResult(null);
      setInvokeError(null);
      setFormMessage(null);
      setRuntimeOverride("");
    } catch {
      setDetail(null);
    }
  };

  useEffect(() => {
    if (selectedId !== null && !creating) {
      loadDetail(selectedId);
    }
  }, [selectedId, creating]);

  const openCreate = () => {
    setCreating(true);
    setFormName("");
    setFormRoute("");
    setFormLanguage("python");
    setFormCode(PYTHON_TEMPLATE);
    setFormTimeout(30);
    setFormMemory(128);
    setFormCpu(0.5);
    setFormNetwork(false);
    setFormRuntime("process");
    setFormEnvRows([]);
    setFormMessage(null);
  };

  const handleLanguageChange = (lang: LanguageId) => {
    setFormLanguage(lang);
    if (
      creating &&
      (formCode.trim() === PYTHON_TEMPLATE.trim() ||
        formCode.trim() === JS_TEMPLATE.trim())
    ) {
      setFormCode(lang === "python" ? PYTHON_TEMPLATE : JS_TEMPLATE);
    }
  };

  const buildPayloadFromForm = (): FunctionPayload => {
    const env_vars: Record<string, string> = {};
    for (const row of formEnvRows) {
      if (row.key.trim()) {
        env_vars[row.key.trim()] = row.value;
      }
    }
    return {
      name: formName.trim(),
      route: formRoute.trim(),
      language: formLanguage,
      code: formCode,
      timeout: formTimeout,
      memory_limit_mb: formMemory,
      cpu_quota: formCpu,
      network_enabled: formNetwork,
      env_vars,
      virtualization: formRuntime,
    };
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setFormMessage(null);
    try {
      const payload = buildPayloadFromForm();
      if (creating) {
        const created = await api.createFunction(payload);
        await onRefresh();
        setCreating(false);
        setSelectedId(created.id);
        setActiveTab("invoke");
      } else if (detail) {
        const updated = await api.updateFunction(detail.id, payload);
        await onRefresh();
        await loadDetail(updated.id);
        setFormMessage({
          type: "ok",
          text: `Saved version ${updated.version} (${updated.build_status})`,
        });
      }
    } catch (err) {
      setFormMessage({
        type: "err",
        text: err instanceof Error ? err.message : "Failed to save function",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!detail) return;
    await api.deleteFunction(detail.id);
    const remaining = functions.filter((f) => f.id !== detail.id);
    setSelectedId(remaining[0]?.id ?? null);
    setDetail(null);
    await onRefresh();
  };

  const handleInvoke = async () => {
    if (!detail) return;
    setInvoking(true);
    setInvokeError(null);
    let parsed: unknown = {};
    try {
      parsed = payloadText.trim() ? JSON.parse(payloadText) : {};
    } catch {
      setInvokeError("Request payload is not valid JSON");
      setInvoking(false);
      return;
    }

    try {
      const res = await api.executeFunction(
        detail.id,
        parsed,
        runtimeOverride || undefined
      );
      setInvokeResult(res);
      await onRefresh();
      const refreshed = await api.getFunction(detail.id);
      setDetail(refreshed);
    } catch (err) {
      setInvokeError(
        err instanceof Error ? err.message : "Function invocation failed"
      );
      await onRefresh();
    } finally {
      setInvoking(false);
    }
  };

  const handleCopyCurl = () => {
    if (!detail) return;
    const origin = window.location.origin;
    const compactJson = payloadText.replace(/\s+/g, " ").trim() || "{}";
    const cmd = `curl -X POST "${origin}/invoke/${detail.route}" -H "Content-Type: application/json" -d '${compactJson}'`;
    navigator.clipboard?.writeText(cmd);
    setCopiedCurl(true);
    setTimeout(() => setCopiedCurl(false), 1800);
  };

  const runtimes = capabilities ? Object.values(capabilities.runtimes) : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[28px] leading-[1.15] font-medium tracking-[-0.01em] text-ink-primary">
            Functions
          </h1>
          <p className="mt-1 text-[14px] text-ink-secondary">
            Deploy, configure isolation tiers, and invoke functions live
          </p>
        </div>

        <button
          onClick={openCreate}
          className="btn-primary h-9 px-4 rounded-[8px] text-[14px] font-medium inline-flex items-center gap-2"
        >
          <Plus size={16} strokeWidth={1.5} />
          <span>New function</span>
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left master rail */}
        <div className="lg:col-span-4 bg-card hairline rounded-[12px] overflow-hidden">
          <div className="p-3 hairline-b">
            <div className="relative">
              <Search
                size={15}
                strokeWidth={1.5}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-muted"
              />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search functions"
                className="input-surface w-full h-9 pl-9 pr-3 rounded-[8px] text-[13px] placeholder:text-ink-muted"
              />
            </div>
          </div>

          <div className="divide-y divide-[rgba(237,237,237,0.06)] max-h-[640px] overflow-y-auto">
            {filtered.length === 0 ? (
              <div className="p-6 text-center text-[13px] text-ink-muted">
                No matching functions
              </div>
            ) : (
              filtered.map((fn) => {
                const isSelected = !creating && selectedId === fn.id;
                return (
                  <button
                    key={fn.id}
                    onClick={() => {
                      setCreating(false);
                      setSelectedId(fn.id);
                    }}
                    className={`w-full text-left px-4 py-3 transition-colors flex flex-col gap-2 ${
                      isSelected ? "bg-raised" : "hover:bg-raised/40"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[14px] font-medium text-ink-primary truncate">
                        {fn.name}
                      </span>
                      <RuntimeBadge runtime={fn.virtualization} />
                    </div>
                    <div className="flex items-center justify-between font-mono text-[12px] text-ink-muted tabular-nums">
                      <span>
                        /{fn.route} · {fn.language}
                      </span>
                      <span>
                        {fn.execution_count > 0
                          ? `${fn.avg_latency_ms.toFixed(1)} ms`
                          : "unrun"}
                      </span>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* Right workspace */}
        <div className="lg:col-span-8 bg-card hairline rounded-[12px] overflow-hidden">
          {creating ? (
            <form onSubmit={handleSave} className="p-6 space-y-5">
              <div className="flex items-center justify-between pb-4 hairline-b">
                <div>
                  <h2 className="text-[18px] font-medium text-ink-primary">
                    Create function
                  </h2>
                  <p className="text-[13px] text-ink-secondary">
                    Define handler code, runtime tier, and sandbox limits
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setCreating(false)}
                  className="btn-secondary h-8 px-3 rounded-[8px] text-[13px]"
                >
                  Cancel
                </button>
              </div>

              <FunctionFormFields
                formName={formName}
                setFormName={setFormName}
                formRoute={formRoute}
                setFormRoute={setFormRoute}
                formLanguage={formLanguage}
                onLanguageChange={handleLanguageChange}
                formCode={formCode}
                setFormCode={setFormCode}
                formTimeout={formTimeout}
                setFormTimeout={setFormTimeout}
                formMemory={formMemory}
                setFormMemory={setFormMemory}
                formCpu={formCpu}
                setFormCpu={setFormCpu}
                formNetwork={formNetwork}
                setFormNetwork={setFormNetwork}
                formRuntime={formRuntime}
                setFormRuntime={setFormRuntime}
                formEnvRows={formEnvRows}
                setFormEnvRows={setFormEnvRows}
                runtimes={runtimes}
              />

              {formMessage && (
                <div
                  className={`p-3 rounded-[8px] text-[13px] hairline ${
                    formMessage.type === "err"
                      ? "bg-negative/10 text-negative"
                      : "bg-positive/10 text-positive"
                  }`}
                >
                  {formMessage.text}
                </div>
              )}

              <div className="flex justify-end gap-3 pt-2">
                <button
                  type="submit"
                  disabled={saving}
                  className="btn-primary h-9 px-4 rounded-[8px] text-[14px] font-medium"
                >
                  {saving ? "Deploying..." : "Deploy function"}
                </button>
              </div>
            </form>
          ) : !detail ? (
            <div className="p-12 text-center text-[14px] text-ink-muted">
              Select a function or create a new one to begin
            </div>
          ) : (
            <div>
              {/* Function header */}
              <div className="px-6 py-4 hairline-b flex flex-wrap items-center justify-between gap-4">
                <div className="space-y-1">
                  <div className="flex items-center gap-3">
                    <h2 className="text-[18px] font-medium text-ink-primary">
                      {detail.name}
                    </h2>
                    <span className="font-mono text-[12px] text-ink-muted">
                      v{detail.version}
                    </span>
                    <StatusDot status={detail.is_active ? "ready" : detail.build_status} />
                  </div>
                  <div className="flex flex-wrap items-center gap-3 font-mono text-[12px] text-ink-secondary">
                    <span>POST /invoke/{detail.route}</span>
                    <span className="text-ink-muted">·</span>
                    <span>{detail.language}</span>
                    <span className="text-ink-muted">·</span>
                    <span>{detail.memory_limit_mb} MB / {detail.timeout}s</span>
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    onClick={handleCopyCurl}
                    className="btn-secondary h-8 px-3 rounded-[8px] text-[13px] inline-flex items-center gap-1.5"
                  >
                    {copiedCurl ? (
                      <Check size={14} strokeWidth={1.5} className="text-positive" />
                    ) : (
                      <Copy size={14} strokeWidth={1.5} />
                    )}
                    <span>{copiedCurl ? "Copied" : "Copy curl"}</span>
                  </button>
                  <button
                    onClick={handleDelete}
                    className="btn-secondary h-8 px-2.5 rounded-[8px] text-ink-muted hover:text-negative"
                    title="Delete function"
                  >
                    <Trash2 size={15} strokeWidth={1.5} />
                  </button>
                </div>
              </div>

              {/* Tabs */}
              <div className="px-6 hairline-b flex items-center gap-6 text-[13px]">
                {(
                  [
                    ["invoke", "Invoke & console"],
                    ["config", "Code & configuration"],
                    ["history", "Build & history"],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    onClick={() => setActiveTab(key)}
                    className={`py-3 border-b-2 transition-colors ${
                      activeTab === key
                        ? "border-accent text-ink-primary font-medium"
                        : "border-transparent text-ink-secondary hover:text-ink-primary"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>

              {activeTab === "invoke" && (
                <div className="p-6 space-y-5">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <label className="text-[13px] text-ink-secondary">
                        Runtime
                      </label>
                      <select
                        value={runtimeOverride}
                        onChange={(e) => setRuntimeOverride(e.target.value)}
                        className="input-surface h-8 px-3 rounded-[8px] text-[13px]"
                      >
                        <option value="">
                          Default ({detail.virtualization})
                        </option>
                        {runtimes.map((rt) => (
                          <option
                            key={rt.id}
                            value={rt.id}
                            disabled={!rt.available}
                          >
                            {rt.label}
                            {!rt.available ? " (unavailable)" : ""}
                          </option>
                        ))}
                      </select>
                    </div>

                    <button
                      onClick={handleInvoke}
                      disabled={invoking || !detail.is_active}
                      className="btn-primary h-9 px-4 rounded-[8px] text-[13px] font-medium inline-flex items-center gap-2"
                    >
                      <Play size={14} strokeWidth={1.5} />
                      <span>{invoking ? "Running..." : "Run invocation"}</span>
                    </button>
                  </div>

                  <div>
                    <div className="flex items-center justify-between mb-1.5">
                      <span className="text-[12px] text-ink-secondary">
                        Event payload (JSON)
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          try {
                            setPayloadText(
                              JSON.stringify(JSON.parse(payloadText), null, 2)
                            );
                          } catch {
                            /* ignore */
                          }
                        }}
                        className="font-mono text-[12px] text-ink-muted hover:text-ink-primary"
                      >
                        Format
                      </button>
                    </div>
                    <textarea
                      value={payloadText}
                      onChange={(e) => setPayloadText(e.target.value)}
                      rows={6}
                      spellCheck={false}
                      className="input-surface w-full p-3 rounded-[8px] font-mono text-[13px] leading-5"
                    />
                  </div>

                  {invokeError && (
                    <div className="p-4 rounded-[8px] bg-negative/10 hairline text-[13px] font-mono text-negative whitespace-pre-wrap">
                      {invokeError}
                    </div>
                  )}

                  {invokeResult && (
                    <div className="space-y-4 pt-2 hairline-t">
                      <div className="flex flex-wrap items-center justify-between gap-4">
                        <div className="flex items-center gap-3">
                          <StatusDot status="success" />
                          <RuntimeBadge runtime={invokeResult.telemetry.runtime} />
                          <span className="font-mono text-[12px] text-ink-secondary tabular-nums">
                            {invokeResult.telemetry.total_time_ms.toFixed(2)} ms total
                          </span>
                          {invokeResult.telemetry.memory_peak_mb !== null && (
                            <span className="font-mono text-[12px] text-ink-muted tabular-nums">
                              {invokeResult.telemetry.memory_peak_mb} MB peak
                            </span>
                          )}
                        </div>
                        <span className="font-mono text-[12px] text-ink-muted">
                          execution #{invokeResult.telemetry.execution_id}
                        </span>
                      </div>

                      <TimingSplitBar
                        initMs={invokeResult.telemetry.init_time_ms}
                        execMs={invokeResult.telemetry.exec_duration_ms}
                        totalMs={invokeResult.telemetry.total_time_ms}
                        isColdStart={invokeResult.telemetry.is_cold_start}
                      />

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                        <div>
                          <div className="text-[12px] text-ink-secondary mb-1.5">
                            Return value
                          </div>
                          <pre className="p-3 rounded-[8px] bg-sidebar hairline font-mono text-[12px] text-ink-primary overflow-x-auto max-h-[240px]">
                            {JSON.stringify(invokeResult.output, null, 2)}
                          </pre>
                        </div>
                        <div>
                          <div className="text-[12px] text-ink-secondary mb-1.5">
                            Captured stdout / stderr
                          </div>
                          <pre className="p-3 rounded-[8px] bg-sidebar hairline font-mono text-[12px] text-ink-secondary overflow-x-auto max-h-[240px] whitespace-pre-wrap">
                            {[
                              invokeResult.telemetry.stdout,
                              invokeResult.telemetry.stderr,
                            ]
                              .filter(Boolean)
                              .join("\n") || "(no console output)"}
                          </pre>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {activeTab === "config" && (
                <form onSubmit={handleSave} className="p-6 space-y-5">
                  <FunctionFormFields
                    formName={formName}
                    setFormName={setFormName}
                    formRoute={formRoute}
                    setFormRoute={setFormRoute}
                    formLanguage={formLanguage}
                    onLanguageChange={handleLanguageChange}
                    formCode={formCode}
                    setFormCode={setFormCode}
                    formTimeout={formTimeout}
                    setFormTimeout={setFormTimeout}
                    formMemory={formMemory}
                    setFormMemory={setFormMemory}
                    formCpu={formCpu}
                    setFormCpu={setFormCpu}
                    formNetwork={formNetwork}
                    setFormNetwork={setFormNetwork}
                    formRuntime={formRuntime}
                    setFormRuntime={setFormRuntime}
                    formEnvRows={formEnvRows}
                    setFormEnvRows={setFormEnvRows}
                    runtimes={runtimes}
                  />

                  {formMessage && (
                    <div
                      className={`p-3 rounded-[8px] text-[13px] hairline ${
                        formMessage.type === "err"
                          ? "bg-negative/10 text-negative"
                          : "bg-positive/10 text-positive"
                      }`}
                    >
                      {formMessage.text}
                    </div>
                  )}

                  <div className="flex justify-end">
                    <button
                      type="submit"
                      disabled={saving}
                      className="btn-primary h-9 px-4 rounded-[8px] text-[14px] font-medium"
                    >
                      {saving ? "Saving..." : "Save and rebuild"}
                    </button>
                  </div>
                </form>
              )}

              {activeTab === "history" && (
                <div className="p-6 space-y-5">
                  <div className="p-4 rounded-[8px] bg-sidebar hairline space-y-2">
                    <div className="flex items-center justify-between text-[13px]">
                      <span className="text-ink-secondary">Build status</span>
                      <StatusDot status={detail.build_status} />
                    </div>
                    <div className="font-mono text-[12px] text-ink-muted whitespace-pre-wrap">
                      {detail.build_log || "No build log recorded"}
                    </div>
                    {(detail.container_image || detail.gvisor_image) && (
                      <div className="pt-2 hairline-t font-mono text-[12px] text-ink-secondary space-y-1">
                        {detail.container_image && (
                          <div>Docker image: {detail.container_image}</div>
                        )}
                        {detail.gvisor_image && (
                          <div>gVisor image: {detail.gvisor_image}</div>
                        )}
                      </div>
                    )}
                  </div>

                  <div>
                    <h3 className="text-[14px] font-medium text-ink-primary mb-3">
                      Recent invocations ({detail.executions.length})
                    </h3>
                    <div className="hairline rounded-[8px] overflow-hidden">
                      <table className="w-full text-left border-collapse">
                        <thead>
                          <tr className="hairline-b text-[12px] text-ink-muted">
                            <th className="py-2.5 px-4 font-normal">Version</th>
                            <th className="py-2.5 px-4 font-normal">Runtime</th>
                            <th className="py-2.5 px-4 font-normal">Status</th>
                            <th className="py-2.5 px-4 font-normal">Start</th>
                            <th className="py-2.5 px-4 font-normal text-right">
                              Total (ms)
                            </th>
                          </tr>
                        </thead>
                        <tbody className="text-[13px] divide-y divide-[rgba(237,237,237,0.06)]">
                          {detail.executions.length === 0 ? (
                            <tr>
                              <td
                                colSpan={5}
                                className="py-6 text-center text-ink-muted"
                              >
                                No runs yet
                              </td>
                            </tr>
                          ) : (
                            detail.executions.slice(0, 12).map((ex) => (
                              <tr key={ex.id}>
                                <td className="py-2.5 px-4 font-mono text-[12px] text-ink-muted">
                                  v{ex.version}
                                </td>
                                <td className="py-2.5 px-4">
                                  <RuntimeBadge runtime={ex.virtualization} />
                                </td>
                                <td className="py-2.5 px-4">
                                  <StatusDot status={ex.status} />
                                </td>
                                <td className="py-2.5 px-4 font-mono text-[12px] text-ink-secondary">
                                  {ex.is_cold_start ? "cold" : "warm"}
                                </td>
                                <td className="py-2.5 px-4 text-right font-mono tabular-nums text-ink-primary">
                                  {ex.execution_time.toFixed(1)}
                                </td>
                              </tr>
                            ))
                          )}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function FunctionFormFields({
  formName,
  setFormName,
  formRoute,
  setFormRoute,
  formLanguage,
  onLanguageChange,
  formCode,
  setFormCode,
  formTimeout,
  setFormTimeout,
  formMemory,
  setFormMemory,
  formCpu,
  setFormCpu,
  formNetwork,
  setFormNetwork,
  formRuntime,
  setFormRuntime,
  formEnvRows,
  setFormEnvRows,
  runtimes,
}: {
  formName: string;
  setFormName: (v: string) => void;
  formRoute: string;
  setFormRoute: (v: string) => void;
  formLanguage: LanguageId;
  onLanguageChange: (v: LanguageId) => void;
  formCode: string;
  setFormCode: (v: string) => void;
  formTimeout: number;
  setFormTimeout: (v: number) => void;
  formMemory: number;
  setFormMemory: (v: number) => void;
  formCpu: number;
  setFormCpu: (v: number) => void;
  formNetwork: boolean;
  setFormNetwork: (v: boolean) => void;
  formRuntime: RuntimeId;
  setFormRuntime: (v: RuntimeId) => void;
  formEnvRows: Array<{ key: string; value: string }>;
  setFormEnvRows: (v: Array<{ key: string; value: string }>) => void;
  runtimes: Array<{ id: RuntimeId; label: string; available: boolean }>;
}) {
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <label className="block text-[12px] text-ink-secondary mb-1.5">
            Function name
          </label>
          <input
            required
            value={formName}
            onChange={(e) => setFormName(e.target.value)}
            placeholder="order-validator"
            className="input-surface w-full h-9 px-3 rounded-[8px] text-[13px]"
          />
        </div>
        <div>
          <label className="block text-[12px] text-ink-secondary mb-1.5">
            HTTP route slug
          </label>
          <input
            required
            value={formRoute}
            onChange={(e) => setFormRoute(e.target.value)}
            placeholder="validate-order"
            className="input-surface w-full h-9 px-3 rounded-[8px] font-mono text-[13px]"
          />
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div>
          <label className="block text-[12px] text-ink-secondary mb-1.5">
            Language
          </label>
          <select
            value={formLanguage}
            onChange={(e) => onLanguageChange(e.target.value as LanguageId)}
            className="input-surface w-full h-9 px-3 rounded-[8px] text-[13px]"
          >
            <option value="python">Python 3.10</option>
            <option value="javascript">Node.js 20</option>
          </select>
        </div>

        <div>
          <label className="block text-[12px] text-ink-secondary mb-1.5">
            Isolation runtime
          </label>
          <select
            value={formRuntime}
            onChange={(e) => setFormRuntime(e.target.value as RuntimeId)}
            className="input-surface w-full h-9 px-3 rounded-[8px] text-[13px]"
          >
            {runtimes.length > 0 ? (
              runtimes.map((rt) => (
                <option key={rt.id} value={rt.id} disabled={!rt.available}>
                  {rt.label}
                  {!rt.available ? " (unavailable)" : ""}
                </option>
              ))
            ) : (
              <>
                <option value="process">Isolated Process Sandbox</option>
                <option value="docker">Docker (runc)</option>
                <option value="gvisor">gVisor (runsc)</option>
              </>
            )}
          </select>
        </div>

        <div>
          <label className="block text-[12px] text-ink-secondary mb-1.5">
            Timeout (seconds)
          </label>
          <input
            type="number"
            min={1}
            max={300}
            value={formTimeout}
            onChange={(e) => setFormTimeout(Number(e.target.value))}
            className="input-surface w-full h-9 px-3 rounded-[8px] font-mono text-[13px] tabular-nums"
          />
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 items-end">
        <div>
          <label className="block text-[12px] text-ink-secondary mb-1.5">
            Memory limit (MB)
          </label>
          <input
            type="number"
            min={32}
            max={2048}
            step={32}
            value={formMemory}
            onChange={(e) => setFormMemory(Number(e.target.value))}
            className="input-surface w-full h-9 px-3 rounded-[8px] font-mono text-[13px] tabular-nums"
          />
        </div>
        <div>
          <label className="block text-[12px] text-ink-secondary mb-1.5">
            CPU quota (vCPU)
          </label>
          <input
            type="number"
            min={0.1}
            max={4}
            step={0.1}
            value={formCpu}
            onChange={(e) => setFormCpu(Number(e.target.value))}
            className="input-surface w-full h-9 px-3 rounded-[8px] font-mono text-[13px] tabular-nums"
          />
        </div>
        <label className="h-9 px-3 rounded-[8px] bg-raised/60 hairline flex items-center justify-between cursor-pointer text-[13px] text-ink-secondary">
          <span>Outbound network</span>
          <input
            type="checkbox"
            checked={formNetwork}
            onChange={(e) => setFormNetwork(e.target.checked)}
            className="accent-accent"
          />
        </label>
      </div>

      <div>
        <div className="flex items-center justify-between mb-1.5">
          <label className="text-[12px] text-ink-secondary">
            Handler source (must export <code className="font-mono">main(event)</code>)
          </label>
          <span className="font-mono text-[12px] text-ink-muted">
            {formLanguage}
          </span>
        </div>
        <textarea
          required
          rows={12}
          value={formCode}
          onChange={(e) => setFormCode(e.target.value)}
          spellCheck={false}
          className="input-surface w-full p-3 rounded-[8px] font-mono text-[13px] leading-5"
        />
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-[12px] text-ink-secondary">
            Environment variables
          </span>
          <button
            type="button"
            onClick={() =>
              setFormEnvRows([...formEnvRows, { key: "", value: "" }])
            }
            className="font-mono text-[12px] text-accent hover:underline"
          >
            Add variable
          </button>
        </div>
        {formEnvRows.map((row, idx) => (
          <div key={idx} className="grid grid-cols-11 gap-2">
            <input
              value={row.key}
              onChange={(e) => {
                const next = [...formEnvRows];
                next[idx].key = e.target.value;
                setFormEnvRows(next);
              }}
              placeholder="KEY"
              className="col-span-5 input-surface h-8 px-2.5 rounded-[6px] font-mono text-[12px]"
            />
            <input
              value={row.value}
              onChange={(e) => {
                const next = [...formEnvRows];
                next[idx].value = e.target.value;
                setFormEnvRows(next);
              }}
              placeholder="value"
              className="col-span-5 input-surface h-8 px-2.5 rounded-[6px] font-mono text-[12px]"
            />
            <button
              type="button"
              onClick={() =>
                setFormEnvRows(formEnvRows.filter((_, i) => i !== idx))
              }
              className="col-span-1 btn-secondary h-8 rounded-[6px] text-[12px] text-ink-muted"
            >
              ×
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
