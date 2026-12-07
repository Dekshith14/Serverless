export type RuntimeId = "process" | "docker" | "gvisor";
export type LanguageId = "python" | "javascript";

export interface ServerlessFunction {
  id: number;
  name: string;
  route: string;
  language: LanguageId;
  code: string;
  timeout: number;
  memory_limit_mb: number;
  cpu_quota: number;
  network_enabled: boolean;
  env_vars: Record<string, string>;
  container_image: string | null;
  gvisor_image: string | null;
  is_active: boolean;
  virtualization: RuntimeId;
  version: number;
  build_status: string;
  build_log: string;
  created_at: number;
  updated_at: number;
  execution_count: number;
  avg_latency_ms: number;
  success_rate: number;
}

export interface ExecutionRecord {
  id: number;
  function_id: number;
  function_name?: string | null;
  version: number;
  start_time: number;
  end_time: number;
  execution_time: number;
  init_time_ms: number;
  exec_duration_ms: number;
  is_cold_start: boolean;
  status: "success" | "error" | "timeout";
  stdout: string;
  stderr: string;
  error_message: string | null;
  memory_peak_mb: number | null;
  virtualization: RuntimeId;
  request_payload: string | null;
  response_payload: string | null;
}

export interface FunctionWithExecutions extends ServerlessFunction {
  executions: ExecutionRecord[];
  benchmarks: BenchmarkRunRecord[];
}

export interface InvocationResponse {
  output: unknown;
  telemetry: {
    execution_id: number;
    function_id: number;
    version: number;
    runtime: RuntimeId;
    is_cold_start: boolean;
    init_time_ms: number;
    exec_duration_ms: number;
    total_time_ms: number;
    memory_peak_mb: number | null;
    stdout: string;
    stderr: string;
  };
}

export interface RuntimeStatSummary {
  count: number;
  avg_ms: number;
  p95_ms: number;
}

export interface TimeseriesBucket {
  timestamp: string;
  label: string;
  total: number;
  success: number;
  errors: number;
  cold_starts: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
}

export interface BenchmarkRuntimeMetrics {
  runtime: RuntimeId;
  iterations: number;
  samples: Array<{
    iteration: number;
    total_ms: number;
    init_ms: number;
    exec_ms: number;
    is_cold_start: boolean;
  }>;
  times_ms: number[];
  min_ms: number;
  max_ms: number;
  mean_ms: number;
  p50_ms: number;
  p95_ms: number;
  stddev_ms: number;
  cold_start_ms: number | null;
  warm_avg_ms: number | null;
}

export interface BenchmarkReport {
  id?: number;
  created_at?: number;
  function_id: number;
  function_name: string;
  language: LanguageId;
  iterations: number;
  runtimes: Record<string, BenchmarkRuntimeMetrics>;
  baseline_runtime: string;
  overhead_vs_baseline_pct: Record<string, number>;
}

export interface BenchmarkRunRecord {
  id: number;
  function_id: number;
  iterations: number;
  results: BenchmarkReport;
  created_at: number;
}

export interface SystemMetrics {
  total_functions: number;
  active_functions: number;
  total_executions: number;
  success_rate: number;
  avg_execution_time: number;
  p50_execution_time: number;
  p95_execution_time: number;
  cold_start_rate: number;
  avg_cold_start_ms: number;
  avg_warm_ms: number;
  virtualization_breakdown: Record<string, number>;
  runtime_stats?: Record<string, RuntimeStatSummary>;
  timeseries: TimeseriesBucket[];
  recent_benchmarks: Array<{
    id: number;
    function_id: number;
    iterations: number;
    created_at: number;
    results: BenchmarkReport;
  }>;
}

export interface RuntimeCapability {
  id: RuntimeId;
  label: string;
  available: boolean;
  isolation: string;
  supports_warm_pool: boolean;
  status: string;
  runtime_name?: string | null;
  stats?: Record<string, unknown>;
}

export interface RuntimeCapabilitiesResponse {
  host: {
    os: string;
    arch: string;
    python_version: string;
    node_available: boolean;
  };
  runtimes: Record<RuntimeId, RuntimeCapability>;
}

export interface FunctionPayload {
  name: string;
  route: string;
  language: LanguageId;
  code: string;
  timeout: number;
  memory_limit_mb: number;
  cpu_quota: number;
  network_enabled: boolean;
  env_vars: Record<string, string>;
  virtualization: RuntimeId;
  is_active?: boolean;
}
