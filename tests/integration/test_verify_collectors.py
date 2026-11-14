from agent_v2.collectors.memory import MemoryCollector
from agent_v2.collectors.disk import DiskCollector
from agent_v2.collectors.network import NetworkCollector
from agent_v2.collectors.probes import ProbeCollector

m = MemoryCollector(agent_id="test-host")
print("=== Memory ===")
for p in m.collect():
  print(p)

d = DiskCollector(agent_id="test-host")
print("=== Disk ===")
for p in d.collect():
  print(p)

n = NetworkCollector(agent_id="test-host")
print("=== Network ===")
for p in n.collect():
  print(p)
