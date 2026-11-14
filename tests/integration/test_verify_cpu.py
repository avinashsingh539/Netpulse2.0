from agent_v2.collectors.cpu import CPUCollector

c = CPUCollector(agent_id="test-host")
pts = c.collect()
print("=== CPU Total ===")
for p in pts:
  if p.get("metric_id") == "cpu.total":
    print(p)
print("=== Per-core ===")
for p in pts:
  if p.get("metric_id") == "cpu.core":
    print(p)
