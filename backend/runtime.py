from __future__ import annotations

from execution_engine.manager import ExecutionManager
from execution_engine.performance_comparison import PerformanceComparison

execution_manager = ExecutionManager()
performance_comparison = PerformanceComparison(manager=execution_manager)
